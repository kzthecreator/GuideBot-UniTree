#!/usr/bin/env python3
"""Read-only cold-boot USB evidence; no serial open, audio or USB reset."""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import subprocess


def collect():
    report = dict(time=datetime.now().isoformat(), uid=os.getuid(), commands={}, devices=[])
    for name, command in [('usb', ['lsusb']), ('usb_tree', ['lsusb', '-t']),
                          ('kernel', ['journalctl', '-k', '-b', '--no-pager', '-o', 'short-monotonic'])]:
        try:
            result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                    universal_newlines=True, timeout=20)
            output = result.stdout
            if name == 'kernel':
                terms = ('usb', 'xhci', 'cdc_acm', 'ch341', 'ch343', 'ttyacm', 'ttyusb')
                output = '\n'.join(line for line in output.splitlines()
                                   if any(term in line.lower() for term in terms))
            report['commands'][name] = dict(code=result.returncode, stdout=output, stderr=result.stderr)
        except (OSError, subprocess.TimeoutExpired) as error:
            report['commands'][name] = dict(error=str(error))
    report['serial_by_id'] = {str(p): str(p.resolve()) for p in Path('/dev/serial/by-id').glob('*')}
    for path in sorted(Path('/sys/bus/usb/devices').glob('*')):
        if not (path / 'idVendor').exists():
            continue
        device = dict(path=str(path), attributes={})
        for attr in ['idVendor', 'idProduct', 'product', 'manufacturer', 'serial', 'authorized',
                     'power/control', 'power/runtime_status']:
            try:
                device['attributes'][attr] = (path / attr).read_text().strip()
            except OSError:
                pass
        report['devices'].append(device)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    report = collect()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open('x', encoding='utf-8') as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2)
    print('USB诊断已保存：' + str(args.output))
    print('控制串口：' + ('已出现' if any('WCH.CN_USB_Single_Serial' in p for p in report['serial_by_id']) else '未出现'))
    if report['commands']['kernel'].get('code') != 0:
        print('未能读取内核日志；请使用sudo执行。')


if __name__ == '__main__':
    main()
