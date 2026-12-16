"""Install the French->English and Arabic->English Argos Translate packages (one-time download, ~100 MB each).

    pip install -r requirements-translate.txt
    python scripts/install_translation_models.py
"""
import sys

try:
    import argostranslate.package as package
except ImportError:
    sys.exit("argostranslate is not installed. Run: pip install -r requirements-translate.txt")

package.update_package_index()
available = package.get_available_packages()
for code in ("fr", "ar"):
    match = next((p for p in available if p.from_code == code and p.to_code == "en"), None)
    if not match:
        print(f"No {code}->en package found in the index.")
        continue
    print(f"Installing {code}->en ...")
    package.install_from_path(match.download())
print("Done. Restart the backend; the header will show 'argos' as a translation engine.")
