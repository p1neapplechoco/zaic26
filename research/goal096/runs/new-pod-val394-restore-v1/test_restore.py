import hashlib
import importlib.util
import io
from pathlib import Path
import tarfile
import tempfile
import unittest
spec=importlib.util.spec_from_file_location('restore',Path(__file__).with_name('restore.py'));r=importlib.util.module_from_spec(spec);spec.loader.exec_module(r)

class Selected(unittest.TestCase):
    def test_only_pinned_metadata_selected_opaque_body_never_written(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);archive=p/'a.tar.gz';pins={}
            with tarfile.open(archive,'w:gz') as t:
                for name,body in [('out/full/CAPTURE.json',b'{"fixture":true}'),('out/full/requests/opaque.json',b'not decoded')]:
                    info=tarfile.TarInfo(name);info.size=len(body);t.addfile(info,io.BytesIO(body));pins[name]=hashlib.sha256(body).hexdigest()
            rows=r.selected_archive(archive,pins,['out/full/CAPTURE.json'],[(None,p/'dest')])
            self.assertEqual(len(rows),1);self.assertTrue((p/'dest/out/full/CAPTURE.json').is_file());self.assertFalse((p/'dest/out/full/requests').exists())
            self.assertEqual(r.selected_archive(archive,pins,['out/full/CAPTURE.json'],[(None,p/'dest')])[0]['action'],'identical_existing')
    def test_unselected_member_hash_mismatch_rejects_before_write(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);archive=p/'a.tar.gz'
            with tarfile.open(archive,'w:gz') as t:
                for name in ['meta','opaque']:
                    info=tarfile.TarInfo(name);info.size=1;t.addfile(info,io.BytesIO(b'x'))
            pins={'meta':hashlib.sha256(b'x').hexdigest(),'opaque':'0'*64}
            with self.assertRaises(ValueError):r.selected_archive(archive,pins,['meta'],[(None,p/'dest')])
            self.assertFalse((p/'dest').exists())
if __name__=='__main__':unittest.main()
