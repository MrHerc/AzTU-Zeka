"""Rebuild cavp/*.rsp from NIST's CAVP archives (README.md): the P-256 sections of the ECDSA files and the 96-bit-IV
sections of the AES-128 GCM files, line for line as NIST wrote them.

    python tests/vectors/webpush/extract_cavp.py 186-3ecdsatestvectors.zip gcmtestvectors.zip
"""
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent / "cavp"
# (archive index, member, output, keep a section whose [..] header lines include this)
JOBS = [(0, "SigVer.rsp", "SigVer_P-256.rsp", "[P-256,"), (0, "PKV.rsp", "PKV_P-256.rsp", "[P-256]"),
        (1, "gcmEncryptExtIV128.rsp", "gcmEncryptExtIV128_IV96.rsp", "[IVlen = 96]"),
        (1, "gcmDecrypt128.rsp", "gcmDecrypt128_IV96.rsp", "[IVlen = 96]")]


def sections(text: str):
    """(header lines, body lines) for each run of '[..]' lines and the records after it, in file order."""
    head: list[str] = []
    body: list[str] = []
    for line in text.splitlines():
        if line.startswith("["):
            if body:
                yield head, body
                head, body = [], []
            head.append(line)
        elif head:
            body.append(line)
    if head:
        yield head, body


def main(archives: list[str]) -> None:
    for idx, member, out, want in JOBS:
        text = zipfile.ZipFile(archives[idx]).read(member).decode("ascii")
        kept = [line for h, b in sections(text) if any(x.startswith(want) for x in h) for line in h + b]
        note = [f"# extracted by tests/vectors/webpush/extract_cavp.py from {member}: the sections with {want}", ""]
        HERE.joinpath(out).write_text("\n".join(note + kept) + "\n", encoding="ascii", newline="\n")


if __name__ == "__main__":
    main(sys.argv[1:3])
