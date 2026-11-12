import hashlib
import importlib.util
import io
from pathlib import Path
import tarfile
import tempfile
import unittest

spec=importlib.util.spec_from_file_location('restore',Path(__file__).with_name('restore.py'))
r=importlib.util.module_from_spec(spec);spec.loader.exec_module(r)


def archive(path, names):
    with tarfile.open(path,'w:gz') as tar:
        for name, body, kind in names:
            entry=tarfile.TarInfo(name);entry.type=kind;entry.size=len(body)
            tar.addfile(entry,io.BytesIO(body))


class Extraction(unittest.TestCase):
    def test_identical_repo_overlap_only_and_changed_bytes_denied(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);packed=root/'a.tar.gz';dest=root/'repo';body=b'fictional'
            archive(packed,[('research/tool.py',body,tarfile.REGTYPE)])
            pins={'research/tool.py':hashlib.sha256(body).hexdigest()}
            result=r.extract(packed,pins,[(None,dest)],False)
            self.assertEqual((dest/'research/tool.py').read_bytes(),body)
            self.assertEqual(result[0]['action'],'created')
            self.assertEqual(r.extract(packed,pins,[(None,dest)],True)[0]['action'],'identical_existing')
            with self.assertRaises(ValueError):r.extract(packed,pins,[(None,dest)],False)
            (dest/'research/tool.py').write_bytes(b'changed')
            with self.assertRaises(ValueError):r.extract(packed,pins,[(None,dest)],True)
            self.assertEqual((dest/'research/tool.py').read_bytes(),b'changed')

    def test_traversal_links_duplicate_hash_and_symlink_parent_denied(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);packed=root/'a.tar.gz';dest=root/'repo';body=b'x';pin=hashlib.sha256(body).hexdigest()
            for names,pins in [([('../escape',body,tarfile.REGTYPE)],{'../escape':pin}),([('link',b'',tarfile.SYMTYPE)],{'link':hashlib.sha256(b'').hexdigest()}),([('ok',body,tarfile.REGTYPE),('ok',body,tarfile.REGTYPE)],{'ok':pin}),([('ok',body,tarfile.REGTYPE)],{'ok':'0'*64})]:
                archive(packed,names)
                with self.assertRaises(ValueError):r.extract(packed,pins,[(None,dest)],False)
                self.assertFalse(dest.exists())
            other=root/'other';other.mkdir();dest.symlink_to(other,target_is_directory=True)
            archive(packed,[('ok',body,tarfile.REGTYPE)])
            with self.assertRaises(ValueError):r.extract(packed,{'ok':pin},[(None,dest)],True)
            self.assertFalse((other/'ok').exists())


if __name__=='__main__':unittest.main()
