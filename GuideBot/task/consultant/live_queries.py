"""Bounded, structured lookups for the park consultation."""
from datetime import datetime, timedelta, timezone
import os
import re

from dotenv import dotenv_values
import requests

from GuideBot.credentials import credential_file
from GuideBot.task.consultant.routing import PARK_ADDRESS

BEIJING = timezone(timedelta(hours=8))
WEATHER_URL = 'https://api.open-meteo.com/v1/forecast'
MAP_URL = 'https://restapi.amap.com'
WEATHER_TERMS = {
    0: '晴', 1: '大致晴朗', 2: '局部多云', 3: '阴', 45: '雾', 48: '雾',
    51: '小毛毛雨', 53: '毛毛雨', 55: '强毛毛雨', 61: '小雨', 63: '中雨',
    65: '大雨', 80: '小阵雨', 81: '阵雨', 82: '强阵雨', 95: '雷暴',
}
LOCAL_WEATHER = re.compile(
    r'(?:请问[，, ]*)?(?:珠海市?香洲区?|珠海市?|香洲区?|本地|这里|这边)?'
    r'(?P<day>今天|明天|后天|现在)?(?:珠海市?香洲区?|珠海市?|香洲区?)?'
    r'(?:的)?(?:天气(?:怎么样|如何|预报)?|气温(?:多少|怎么样)?|(?:会不会|会|有没有|是否|有)?(?:下雨|降雨))'
    r'[吗呢？?。！!\s]*'
)


class LiveQueries:
    def __init__(self, *, http=requests, clock=lambda: datetime.now(BEIJING)):
        self.http, self.clock = http, clock

    def _json(self, url, **params):
        response = self.http.get(url, params=params, timeout=(1.5, 2))
        response.raise_for_status()
        return response.json()

    def lookup(self, text, route):
        now = self.clock()
        if re.fullmatch(r'(?:请问)?(?:现在|此刻)?(?:北京时间)?(?:几点(?:钟)?了?|什么时间|是白天还是晚上)[？?。\s]*', text):
            return 'clock', '本机北京时间为 ' + now.strftime('%Y-%m-%d %H:%M') + '。'
        text = re.sub(r'^(?:(?:啊|嗯|呃|我问一下|问一下)[，,、 ]+)+', '', text.strip())
        weather = LOCAL_WEATHER.fullmatch(text.strip())
        english_weather = re.fullmatch(
            r"(?:what(?:'s| is) the |how(?:'s| is) the )?weather(?: (?:here|in (?:zhuhai|xiangzhou)))?"
            r"(?: (?P<day>today|tomorrow))?[?.!\s]*", text.strip(), re.I)
        if weather or english_weather:
            day = (weather or english_weather).group('day')
            return 'open_meteo', self.weather('明天' if day and day.lower() == 'tomorrow' else day, now)

        key = os.getenv('AMAP_API_KEY', '').strip()
        if not key:
            path = credential_file('amap.env', 'AMAP_CONFIG_FILE')
            if path.is_file():
                key = (dotenv_values(path, interpolate=False).get('AMAP_API_KEY') or '').strip()
        driving = re.fullmatch(r'(?:请问)?(?:从这里|从园区|从香洲创港中心)到(.{1,60}?)(?:大概)?(?:开车|驾车)(?:大概)?(?:需要|要)?(?:多久|多长时间)[？?。\s]*', text)
        if key and driving:
            return 'amap_driving', self.driving(key, driving.group(1))
        if key and route == 'LOCAL_POI':
            return 'amap_poi', self.nearby(key, text)
        return None

    def weather(self, day, now):
        target = (now + timedelta(days={'明天': 1, '后天': 2}.get(day, 0))).date().isoformat()
        data = self._json(WEATHER_URL, latitude=22.22, longitude=113.49,
                          timezone='Asia/Shanghai', forecast_days=3,
                          current='temperature_2m,weather_code',
                          daily='weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max')
        if data['timezone'] != 'Asia/Shanghai':
            raise ValueError('Unexpected weather timezone')
        daily = data['daily']
        index = daily['time'].index(target)
        code = int(daily['weather_code'][index])
        low, high, rain = (float(daily[field][index]) for field in
                           ('temperature_2m_min', 'temperature_2m_max', 'precipitation_probability_max'))
        fact = (f'Open-Meteo 珠海香洲 {target} 的模式预报为{WEATHER_TERMS.get(code, "天气类型未确认")}，'
                f'气温 {low:g} 至 {high:g} 摄氏度，最高降水概率 {rain:g}%。')
        if day == '现在':
            current = data['current']
            observed = datetime.fromisoformat(current['time']).replace(tzinfo=BEIJING)
            if abs((now-observed).total_seconds()) <= 3600:
                fact += f'北京时间 {current["time"]} 的模式估计气温为 {float(current["temperature_2m"]):g} 摄氏度。'
        return fact

    def _map(self, path, key, **params):
        data = self._json(MAP_URL+path, key=key, **params)
        if data.get('status') != '1':
            raise ValueError('Map query rejected')
        return data

    def _park_location(self, key):
        return self._map('/v3/geocode/geo', key, address=PARK_ADDRESS, city='珠海')['geocodes'][0]['location']

    def nearby(self, key, text):
        category = next(name for name in ('餐厅', '饭店', '酒店', '银行', '便利店') if name in text)
        rows = self._map('/v3/place/around', key, location=self._park_location(key), keywords=category,
                         radius=1500, offset=3, sortrule='distance')['pois']
        if not rows:
            return f'高德地图在园区周边 1.5 公里内暂未查到已收录的{category}，请说明此查询范围。'
        facts = [dict(name=row['name'], address=row.get('address'), distance_m=int(row['distance'])) for row in rows[:3]]
        return '高德周边查询返回的候选商户为 ' + str(facts) + '。距离为地图直线距离，营业状态未核实。'

    def driving(self, key, destination):
        candidates = self._map('/v3/geocode/geo', key, address=destination)['geocodes']
        if len(candidates) != 1 or candidates[0].get('level') in ('省', '市', '区县'):
            raise ValueError('Destination could not be resolved uniquely')
        row = candidates[0]
        path = self._map('/v3/direction/driving', key, origin=self._park_location(key),
                         destination=row['location'])['route']['paths'][0]
        return (f'高德从香洲创港中心到{row["formatted_address"]}的驾车预估约 '
                f'{max(1, round(int(path["duration"])/60))} 分钟，'
                f'路线约 {int(path["distance"])/1000:.1f} 公里。')
