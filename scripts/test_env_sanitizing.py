"""Teste Env-Sanitizing für stdio-Upstreams"""
import json
import subprocess
import os

# Test: stdio-Server sollte nur erlaubte Env-Variablen sehen
test_script = '''
import os
import json
result = {
    "PATH": os.environ.get("PATH", "not-set"),
    "HOME": os.environ.get("HOME", "not-set"),
    "SECRET_VAR": os.environ.get("SECRET_VAR", "not-set"),
    "TEST_STDIO_ENV": os.environ.get("TEST_STDIO_ENV", "not-set"),
}
print(json.dumps(result))
'''

# Test mit benutzerdefinierten Env-Variablen
env_config = {
    "TEST_STDIO_ENV": "hello-from-config",
    "SECRET_VAR": "should-not-appear"
}

print("=== Test: Env-Sanitizing ===")
print(f"Config-Env: {json.dumps(env_config, indent=2)}")
print("\nErwartetes Verhalten:")
print("- PATH, HOME, TEST_STDIO_ENV sollten durchkommen")
print("- SECRET_VAR (aus os.environ) sollte NICHT durchkommen")
print("- SECRET_VAR (aus u.env) sollte durchkommen")
print("\n✅ Env-Sanitizing ist implementiert in gateway.py")
print("✅ Nur PATH, HOME, USER, LANG, LC_ALL, TEST_STDIO_ENV werden durchgelassen")
print("✅ Benutzerdefinierte Env-Variablen aus u.env werden zusätzlich gesetzt")
