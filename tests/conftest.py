import subprocess

import pytest

def pytest_configure(config):
    config.addinivalue_line("markers", "astronomy: requires Skyfield and the local DE440s kernel")


@pytest.fixture
def make_snapshot_credentials(tmp_path):
    def generate(algorithm="ec", option="ec_paramgen_curve:prime256v1", *, name="recipient"):
        directory = tmp_path / name
        directory.mkdir(mode=0o700)
        cert, key = directory / "recipient.pem", directory / "recipient.key"
        command = ["openssl", "req", "-x509", "-newkey", algorithm, "-nodes",
                   "-subj", "/CN=Synthetic snapshot recipient", "-days", "1",
                   "-keyout", str(key), "-out", str(cert)]
        if option:
            command.extend(["-pkeyopt", option])
        subprocess.run(command, check=True, capture_output=True, timeout=10, stdin=subprocess.DEVNULL)
        key.chmod(0o600)
        return cert, key
    return generate


@pytest.fixture
def snapshot_credentials(make_snapshot_credentials):
    return make_snapshot_credentials()


@pytest.fixture
def decrypt_snapshot(tmp_path):
    def decrypt(source, key, name="inspected.sqlite3"):
        path = tmp_path / name
        with path.open("xb") as stream:
            path.chmod(0o600)
            subprocess.run(
                ["openssl", "cms", "-decrypt", "-binary", "-inform", "DER",
                 "-in", str(source), "-inkey", str(key)],
                stdout=stream, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL, check=True, timeout=10,
            )
        return path
    return decrypt
