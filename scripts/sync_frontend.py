import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INDEX_PATH = os.path.join(ROOT, "static", "index.html")
COMPONENTS_DIR = os.path.join(ROOT, "static", "components")


def find_matching_div_end(html: str, start_idx: int) -> int:
    """Encuentra el índice de cierre </div> correspondiente al <div abierto en start_idx."""
    tag_re = re.compile(r"</?div\b[^>]*>", re.IGNORECASE)
    depth = 0
    for m in tag_re.finditer(html, start_idx):
        tok = m.group(0).lower()
        if tok.startswith("</div"):
            depth -= 1
            if depth == 0:
                return m.end()
        else:
            depth += 1
    return -1


def sync_components(from_index: bool = False) -> int:
    with open(INDEX_PATH, "r", encoding="utf-8") as f:
        index_html = f.read()

    updated = 0
    comp_files = []
    for dirpath, _, filenames in os.walk(COMPONENTS_DIR):
        for fn in sorted(filenames):
            if fn.endswith(".html"):
                comp_files.append(os.path.join(dirpath, fn))

    for fp in comp_files:
        with open(fp, "r", encoding="utf-8") as f:
            comp_html = f.read().strip()
        if not comp_html.startswith("<div"):
            continue
        first_line = comp_html.splitlines()[0].strip()
        pos = index_html.find(first_line)
        if pos == -1:
            continue
        end_pos = find_matching_div_end(index_html, pos)
        if end_pos == -1:
            continue
        existing_block = index_html[pos:end_pos].strip()
        if existing_block != comp_html:
            updated += 1
            if from_index:
                with open(fp, "w", encoding="utf-8") as f:
                    f.write("      " + existing_block + "\n")
            else:
                index_html = index_html[:pos] + comp_html + index_html[end_pos:]

    if updated > 0 and not from_index:
        with open(INDEX_PATH, "w", encoding="utf-8") as f:
            f.write(index_html)

    mode_str = "index.html -> components/*" if from_index else "components/* -> index.html"
    print(f"[sync_frontend ({mode_str})] Componentes verificados: {len(comp_files)} | Bloques sincronizados: {updated}")
    return updated


if __name__ == "__main__":
    from_idx = "--from-index" in sys.argv
    sync_components(from_index=from_idx)
