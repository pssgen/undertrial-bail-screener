"""Stop case papers and keys reaching the public repository. Checks every tracked or staged file."""
import os, re, subprocess, sys
files = subprocess.run(["git", "ls-files", "-c", "-o", "--exclude-standard"], capture_output=True, text=True, check=True).stdout.split("\n")
files = [f for f in files if os.path.isfile(f)]
OK = {"samples/chargesheet.pdf", "samples/chargesheet.txt", "samples/ecourts-page.txt", "samples/register.csv"}
bad = [f for f in files if f and f not in OK and (re.search(r"\.(pdf|docx?|csv|png|jpe?g|webp|gif|parquet|env|pem|key|gguf)$|(^|/)\.env|case-data|settings\.json$|cases\.json$", f, re.I) or f.startswith("samples/"))]
for f in files:
    if f and not f.endswith((".woff2", ".pdf")) and "check_private" not in f:
        t = open(f, encoding="utf-8", errors="replace").read()
        if re.search(r"sk-[A-Za-z0-9_-]{20}|AIza[\w-]{30}|gh[pousr]_\w{30}|BEGIN [A-Z ]*PRIVATE", t):
            bad.append(f + " (looks like a key)")
print("\n".join(["Do not push:"] + bad) if bad else "Nothing private found.")
sys.exit(bool(bad))
