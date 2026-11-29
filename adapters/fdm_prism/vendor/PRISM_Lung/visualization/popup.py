"""Small CSV summary viewer; no original GUI source was present in the bundles."""
import argparse
import csv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

def read_rows(path):
    path = Path(path).expanduser()
    if not path.is_absolute():
        path = ROOT / path
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        columns = reader.fieldnames
        if not columns:
            raise ValueError("Summary CSV needs a header")
        rows = list(reader)
    return columns, rows

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--results", default=str(ROOT / "examples/summary.csv"))
    parser.add_argument("--font", default="Noto Sans CJK TC")
    args = parser.parse_args()
    columns, rows = read_rows(args.results)
    import tkinter as tk
    from tkinter import ttk
    window = tk.Tk()
    window.title("Federated PRISM 結果摘要")
    window.geometry("1100x550")
    ttk.Style().configure("Treeview", font=(args.font, 11), rowheight=28)
    ttk.Label(window, text=f"{args.results}   |   {len(rows)} rows").pack(anchor="w")
    frame = ttk.Frame(window)
    frame.pack(fill="both", expand=True)
    tree = ttk.Treeview(frame, columns=columns, show="headings")
    for column in columns:
        tree.heading(column, text=column)
        tree.column(column, width=170)
    for row in rows:
        tree.insert("", "end", values=[row.get(column, "") for column in columns])
    xbar = ttk.Scrollbar(frame, orient="horizontal", command=tree.xview)
    ybar = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
    tree.configure(xscrollcommand=xbar.set, yscrollcommand=ybar.set)
    tree.grid(row=0, column=0, sticky="nsew")
    xbar.grid(row=1, column=0, sticky="ew")
    ybar.grid(row=0, column=1, sticky="ns")
    frame.rowconfigure(0, weight=1)
    frame.columnconfigure(0, weight=1)
    window.mainloop()

if __name__ == "__main__":
    main()
