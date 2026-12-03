"""Install pinned, OFL-licensed display font during the Railway image build.
No external font requests are made by visitors' browsers.
"""
from pathlib import Path
from urllib.request import urlopen
import io, tarfile, time

VERSION = '5.3.0'
URL = f'https://registry.npmjs.org/@fontsource/russo-one/-/russo-one-{VERSION}.tgz'
HERE = Path(__file__).resolve().parent
SUBSETS = ('latin', 'latin-ext', 'cyrillic')

def install():
    for attempt in range(3):
        try:
            with urlopen(URL, timeout=30) as response:
                archive = response.read(2_000_001)
            if len(archive) > 2_000_000:
                raise ValueError('Unexpected font archive size')
            with tarfile.open(fileobj=io.BytesIO(archive), mode='r:gz') as package:
                files = {}
                for subset in SUBSETS:
                    name = f'russo-one-{subset}-400-normal.woff2'
                    with package.extractfile('package/files/'+name) as src:
                        data = src.read(250_001)
                    if data[:4] != b'wOF2' or len(data)>250_000:
                        raise ValueError('Invalid font: '+name)
                    files[name] = data
                license_name = next((name for name in ('package/LICENSE','package/OFL.txt','package/LICENSE.txt') if name in package.getnames()), None)
                if not license_name:
                    raise ValueError('Font license is missing')
                files['russo-one-LICENSE.txt'] = package.extractfile(license_name).read(50_001)
            for name, data in files.items():
                (HERE/name).write_bytes(data)
            print('Installed Russo One '+VERSION, flush=True)
            return
        except Exception as exc:
            if attempt == 2:
                raise RuntimeError('Pinned display font download failed; retry deployment') from exc
            time.sleep(2**attempt)

if __name__ == '__main__':
    install()
