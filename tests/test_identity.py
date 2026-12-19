import hashlib
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from core import identity, skill_package as package

PASSWORD = b"synthetic-test-password"

class IdentityTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.source=self.root/"source"
        self.target=self.root/"target"
        self.source.mkdir()
        self.target.mkdir()
        package.create(self.source,"sample","Sample")
        self.key=self.root/"publisher.pub"
        self.fp=identity.generate(self.source,PASSWORD)["fingerprint"]
        identity.export_public(self.source,self.key,PASSWORD)
        self.file=self.root/"sample.arandu"

    def signed(self):
        return package.export(self.source,"sample",self.file,sign_password=PASSWORD)

    def trust(self):
        return identity.trust(self.target,self.key,self.fp,"Test publisher")

    def rewrite(self,change):
        with zipfile.ZipFile(self.file) as z:
            contents={name:z.read(name) for name in z.namelist()}
        meta=json.loads(contents.pop("package.json"))
        change(meta,contents)
        with zipfile.ZipFile(self.file,"w") as z:
            for name,data in contents.items():
                z.writestr(name,data)
            z.writestr("package.json",json.dumps(meta))

    def test_encrypted_key_and_no_overwrite(self):
        key=self.source/"data/identity.pem"
        before=key.read_bytes()
        self.assertTrue(before.startswith(b"-----BEGIN ENCRYPTED PRIVATE KEY-----"))
        self.assertTrue(self.key.read_bytes().startswith(b"-----BEGIN PUBLIC KEY-----"))
        with self.assertRaises(ValueError):
            identity.generate(self.source,PASSWORD)
        with self.assertRaises(ValueError):
            identity.load_private(self.source,b"incorrect")
        self.assertEqual(before,key.read_bytes())
        with self.assertRaises(ValueError):
            identity.export_public(self.source,self.key,PASSWORD)

    def test_unknown_signer_requires_explicit_trust(self):
        result=self.signed()
        self.assertTrue(result["signed"])
        inspected=package.inspect(self.file,root=self.target)
        self.assertTrue(inspected["signature_valid"])
        self.assertFalse(inspected["authenticated"])
        self.assertEqual(inspected["signature_status"],"untrusted")
        with self.assertRaises(PermissionError):
            package.install(self.target,self.file,trusted=True)
        with self.assertRaises(ValueError):
            identity.trust(self.target,self.key,"0"*64,"incorrect")
        self.trust()
        self.assertTrue(package.inspect(self.file,root=self.target)["authenticated"])
        with self.assertRaises(PermissionError):
            package.install(self.target,self.file,require_signed=True)
        result=package.install(self.target,self.file,trusted=True,require_signed=True)
        self.assertTrue(result["authenticated"])
        self.assertEqual(result["signer_fingerprint"],self.fp)
        with zipfile.ZipFile(self.file) as z:
            self.assertEqual(set(z.namelist()),{"manifest.toml","SKILL.md","package.json"})

    def test_signature_rejects_changed_version(self):
        self.signed()
        self.rewrite(lambda meta,files: meta.update(version="9.9.9"))
        with self.assertRaisesRegex(ValueError,"Assinatura"):
            package.inspect(self.file)

    def test_signature_rejects_recomputed_inventory(self):
        self.signed()
        def mutate(meta,files):
            files["SKILL.md"]=b"tampered"
            # Recompute the public inventory; signature still cannot be forged.
            new=package._metadata(files,meta["version"])
            meta.update(new)
            meta["format"]=2
        self.rewrite(mutate)
        with self.assertRaisesRegex(ValueError,"Assinatura"):
            package.inspect(self.file)

    def test_revocation_blocks_install_and_retrust(self):
        self.signed()
        self.trust()
        identity.revoke(self.target,self.fp)
        self.assertEqual(package.inspect(self.file,root=self.target)["signature_status"],"revoked")
        self.assertTrue(identity.list_publishers(self.target)[0]["revoked"])
        with self.assertRaises(PermissionError):
            package.install(self.target,self.file,trusted=True)
        with self.assertRaises(PermissionError):
            self.trust()

    def test_preemptive_revocation(self):
        identity.revoke(self.target,self.fp)
        with self.assertRaises(PermissionError):
            self.trust()

    def test_legacy_and_downgrade_strict_mode(self):
        self.signed()
        def strip(meta,files):
            meta.pop("signer")
            meta.pop("signature")
            meta["format"]=1
        self.rewrite(strip)
        self.assertEqual(package.inspect(self.file,root=self.target)["signature_status"],"unsigned")
        with self.assertRaises(PermissionError):
            package.install(self.target,self.file,trusted=True,require_signed=True)
        result=package.install(self.target,self.file,trusted=True)
        self.assertFalse(result["authenticated"])

    def test_invalid_signature_encoding(self):
        self.signed()
        self.rewrite(lambda meta,files: meta.update(signature="bad"))
        with self.assertRaises(ValueError):
            package.inspect(self.file)

if __name__=="__main__":
    unittest.main()
