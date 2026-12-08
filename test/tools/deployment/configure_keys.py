"""Interactively save this account's API credentials without echo or logs."""
import argparse
import getpass
import json
import os
from pathlib import Path
import re
import tempfile


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--doubao-auth',choices=('key','app'),default='key')
    args=parser.parse_args()
    path=Path.home()/'.config/guidebot/conversation.env'
    path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    if path.is_symlink():raise RuntimeError('Refusing a symlink credential file')
    content=path.read_text() if path.exists() else ''
    names=['SEEDUPLEX_API_KEY'] if args.doubao_auth=='key' else ['SEEDUPLEX_APP_ID','SEEDUPLEX_ACCESS_TOKEN']
    names+=['DEEPSEEK_API_KEY']
    changed=0
    for name in names:
        value=getpass.getpass(name+'（隐藏输入；直接回车保留现有值）：').strip()
        if not value:continue
        if any(c in value for c in '\r\n\0'):raise ValueError('Invalid credential characters')
        line=name+'='+json.dumps(value,ensure_ascii=False)
        pattern=r'^(?:export\s+)?'+re.escape(name)+r'\s*=.*$'
        if re.search(pattern,content,re.M):content=re.sub(pattern,lambda m:line,content,flags=re.M)
        else:content=content.rstrip('\n')+'\n'+line+'\n'
        changed+=1
    if not changed:
        print('没有修改配置。');return
    fd,temp=tempfile.mkstemp(prefix='.credentials-',dir=str(path.parent))
    try:
        with os.fdopen(fd,'w') as stream:
            stream.write(content);stream.flush();os.fsync(stream.fileno())
        os.chmod(temp,0o600)
        os.replace(temp,str(path))
    finally:
        if os.path.exists(temp):os.unlink(temp)
    print('已保存到 '+str(path)+'，权限600。密钥未显示。')


if __name__=='__main__':main()
