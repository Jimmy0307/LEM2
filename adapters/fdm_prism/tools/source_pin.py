"""Check/refresh the reviewed vendored PRISM hash; hashing is not parity verification."""
import argparse,hashlib,json,re
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--write',action='store_true',help='update the pin after reviewing source changes; run parity tests before committing');args=p.parse_args()
    source=ROOT/'vendor/PRISM_Lung/federated_prism'
    contents={str(p.relative_to(source)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(source.rglob('*.py'))}
    actual=hashlib.sha256(json.dumps(contents,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    adapter=ROOT/'src/fdm_prism/__init__.py';text=adapter.read_text();old=re.search(r'EXPECTED_SOURCE_SHA256 = "([a-f0-9]{64})"',text).group(1)
    if args.write:
        adapter.write_text(text.replace(f'EXPECTED_SOURCE_SHA256 = "{old}"',f'EXPECTED_SOURCE_SHA256 = "{actual}"'))
        meta=ROOT/'PROVENANCE.json';data=json.loads(meta.read_text());data['vendored_package_sha256']=actual;data['vendored_modified_from_origin']=actual!='c216a17cf21926b73771fb205ed1d217cf9c0790295f01097caf0de1466d1d73';meta.write_text(json.dumps(data,indent=2)+'\n')
        print('Pin updated. This does not certify equivalence; run both upstream and adapter tests before committing.')
    elif actual!=old:raise SystemExit(f'Source changed: expected {old}, actual {actual}. Review changes, refresh pin explicitly and rerun tests.')
    else:print('PASS: vendored source matches adapter pin',actual)
if __name__=='__main__':main()
