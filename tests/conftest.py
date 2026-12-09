def pytest_configure(config):
    config.addinivalue_line("markers", "astronomy: requires Skyfield and the local DE440s kernel")
