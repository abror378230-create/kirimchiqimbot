#!/usr/bin/env python3
"""Nazorat Bot — sozlash oynasi.

Ishga tushirish:   python setup.py
Oyna ochiladi: Bot token va Telegram ID kiritiladi -> .env yoziladi -> (ixtiyoriy) bot ishga tushadi.
Oyna ochilmasa (Tkinter yo'q yoki server), savollar terminalning o'zida so'raladi.
"""
import re
import secrets
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ENV_PATH = HERE / ".env"
TOKEN_RE = re.compile(r"^\d{6,12}:[A-Za-z0-9_-]{30,}$")


# ---------------------------------------------------------------- .env bilan ishlash
def read_env(path: Path = ENV_PATH) -> dict:
    data = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                data[k.strip()] = v.strip()
    return data


def validate(token: str, tg_id: str) -> list:
    errors = []
    if not TOKEN_RE.match(token.strip()):
        errors.append("Bot token noto'g'ri. Ko'rinishi: 123456789:AAH... (@BotFather bergan token).")
    if not tg_id.strip().isdigit():
        errors.append("Telegram ID faqat raqamlardan iborat bo'lsin (ID ni @userinfobot dan bilib oling).")
    return errors


def write_env(values: dict, path: Path = ENV_PATH) -> None:
    """Mavjud .env dagi boshqa qatorlarni saqlab, berilgan kalitlarni yangilaydi."""
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    left = dict(values)
    out = []
    for line in lines:
        key = line.split("=", 1)[0].strip() if "=" in line and not line.lstrip().startswith("#") else None
        if key in left:
            out.append(f"{key}={left.pop(key)}")
        else:
            out.append(line)
    out += [f"{k}={v}" for k, v in left.items()]
    path.write_text("\n".join(out) + "\n", encoding="utf-8")
    try:
        path.chmod(0o600)  # faqat egasi o'qisin (Windows'da e'tiborsiz qoladi)
    except Exception:
        pass


def build_values(token, tg_id, ctrl_pwd, boss_pwd, old: dict) -> dict:
    return {
        "BOT_TOKEN": token.strip(),
        "OWNER_ID": tg_id.strip(),
        "CONTROLLER_LOGIN": old.get("CONTROLLER_LOGIN") or "nazoratchi",
        "CONTROLLER_PASSWORD": ctrl_pwd.strip() or old.get("CONTROLLER_PASSWORD") or secrets.token_urlsafe(8),
        "RAHBAR_LOGIN": old.get("RAHBAR_LOGIN") or "rahbar",
        "RAHBAR_PASSWORD": boss_pwd.strip() or old.get("RAHBAR_PASSWORD") or secrets.token_urlsafe(8),
        "ADMIN_LOGIN": old.get("ADMIN_LOGIN") or "admin",
        "ADMIN_PASSWORD": old.get("ADMIN_PASSWORD") or secrets.token_urlsafe(10),
        # Filial parollarini shifrlash kaliti. O'zgartirmang: o'zgarsa saqlangan parollarni ko'rib bo'lmaydi
        "SECRET_KEY": old.get("SECRET_KEY") or secrets.token_urlsafe(32),
    }


def railway_command(v: dict) -> str:
    sets = " ".join(f'--set "{k}={v[k]}"' for k in v)
    return f"railway variables {sets}"


# ---------------------------------------------------------------- Oyna (Tkinter)
def ask_gui(old: dict):
    """(values, run_bot) yoki None (bekor qilindi). Tkinter yo'q bo'lsa ImportError/TclError ko'taradi."""
    import tkinter as tk
    from tkinter import messagebox, ttk

    root = tk.Tk()
    root.withdraw()
    win = tk.Toplevel(root)
    win.title("Nazorat Bot — sozlash")
    win.resizable(False, False)
    win.attributes("-topmost", True)
    win.grab_set()  # modal: shu oyna yopilmaguncha boshqasiga o'tib bo'lmaydi
    win.protocol("WM_DELETE_WINDOW", win.destroy)

    result = {"values": None, "run": False}
    frm = ttk.Frame(win, padding=18)
    frm.grid()

    ttk.Label(frm, text="🤖 Nazorat Bot sozlamalari", font=("Segoe UI", 14, "bold")).grid(
        row=0, column=0, columnspan=2, pady=(0, 12), sticky="w")

    def field(row, label, value="", show=None, hint=None):
        ttk.Label(frm, text=label).grid(row=row, column=0, sticky="w", pady=(6, 0))
        var = tk.StringVar(value=value)
        ttk.Entry(frm, textvariable=var, width=52, show=show or "").grid(row=row, column=1, pady=(6, 0), padx=(10, 0))
        if hint:
            ttk.Label(frm, text=hint, foreground="#666").grid(row=row + 1, column=1, sticky="w", padx=(10, 0))
        return var

    token = field(1, "Bot token:", old.get("BOT_TOKEN", ""), hint="@BotFather dan olingan token")
    tg_id = field(3, "Telegram ID:", old.get("OWNER_ID", ""), hint="Sizning ID raqamingiz (@userinfobot ga /start yozing)")
    ctrl = field(5, "Nazoratchi paroli:", old.get("CONTROLLER_PASSWORD", ""), hint="Bo'sh qoldirsangiz, avtomatik yaratiladi")
    boss = field(7, "Rahbar paroli:", old.get("RAHBAR_PASSWORD", ""), hint="Bo'sh qoldirsangiz, avtomatik yaratiladi")

    ttk.Label(frm, text="ℹ️ Bu Telegram ID egasi Rahbar bo'limiga parolsiz kiradi va bot ishga tushganda xabar oladi.",
              foreground="#666", wraplength=470).grid(row=9, column=0, columnspan=2, sticky="w", pady=(10, 0))

    def submit(run):
        errors = validate(token.get(), tg_id.get())
        if errors:
            messagebox.showerror("Xato", "\n\n".join(errors), parent=win)
            return
        result["values"] = build_values(token.get(), tg_id.get(), ctrl.get(), boss.get(), old)
        result["run"] = run
        win.destroy()

    btns = ttk.Frame(frm)
    btns.grid(row=10, column=0, columnspan=2, pady=(16, 0), sticky="e")
    ttk.Button(btns, text="Bekor qilish", command=win.destroy).grid(row=0, column=0, padx=4)
    ttk.Button(btns, text="💾 Saqlash", command=lambda: submit(False)).grid(row=0, column=1, padx=4)
    ttk.Button(btns, text="▶️ Saqlash va ishga tushirish", command=lambda: submit(True)).grid(row=0, column=2, padx=4)

    win.update_idletasks()  # oynani ekran o'rtasiga qo'yish
    w, h = win.winfo_width(), win.winfo_height()
    win.geometry(f"+{(win.winfo_screenwidth() - w) // 2}+{(win.winfo_screenheight() - h) // 3}")
    root.wait_window(win)
    root.destroy()
    return (result["values"], result["run"]) if result["values"] else None


# ---------------------------------------------------------------- Terminal (zaxira)
def ask_cli(old: dict):
    print("\n🤖 Nazorat Bot sozlamalari (oyna ochilmadi, terminal orqali)\n")
    while True:
        token = input(f"Bot token [{'saqlangan' if old.get('BOT_TOKEN') else ''}]: ").strip() or old.get("BOT_TOKEN", "")
        tg_id = input(f"Telegram ID [{old.get('OWNER_ID', '')}]: ").strip() or old.get("OWNER_ID", "")
        errors = validate(token, tg_id)
        if not errors:
            break
        print("\n".join("❌ " + e for e in errors) + "\n")
    ctrl = input("Nazoratchi paroli (bo'sh = avtomatik): ")
    boss = input("Rahbar paroli (bo'sh = avtomatik): ")
    run = input("Botni hozir ishga tushiraymi? [Y/n]: ").strip().lower() != "n"
    return build_values(token, tg_id, ctrl, boss, old), run


# ---------------------------------------------------------------- Ishga tushirish
def ensure_deps():
    try:
        import aiogram  # noqa: F401
        import dotenv  # noqa: F401
        import openpyxl  # noqa: F401
    except ImportError:
        print("📦 Kutubxonalar o'rnatilmoqda (bir marta)...")
        subprocess.check_call([sys.executable, "-m", "pip", "install", "-r", str(HERE / "requirements.txt")])


def main():
    old = read_env()
    try:
        answer = ask_gui(old)
    except Exception as e:  # ImportError (tkinter yo'q) yoki TclError (ekran yo'q)
        print(f"ℹ️ Oyna ochib bo'lmadi ({type(e).__name__}). Linux'da: sudo apt install python3-tk")
        answer = ask_cli(old)
    if not answer:
        print("Bekor qilindi. Hech narsa o'zgarmadi.")
        return
    values, run = answer
    write_env(values)
    print(f"\n✅ Sozlamalar saqlandi: {ENV_PATH}")
    print(f"   Nazoratchi: login «{values['CONTROLLER_LOGIN']}», parol «{values['CONTROLLER_PASSWORD']}»")
    print(f"   Rahbar:     login «{values['RAHBAR_LOGIN']}», parol «{values['RAHBAR_PASSWORD']}»")
    print(f"   Admin (/admin): login «{values['ADMIN_LOGIN']}», parol «{values['ADMIN_PASSWORD']}»")
    print("\nRailway'ga joylash uchun (Variables ni saytdan ham kiritsa bo'ladi):")
    print("   " + railway_command(values) + "\n")
    if run:
        ensure_deps()
        print("🚀 Bot ishga tushmoqda... (to'xtatish: Ctrl+C)\n")
        try:
            subprocess.call([sys.executable, str(HERE / "main.py")], cwd=str(HERE))
        except KeyboardInterrupt:
            print("\nBot to'xtatildi.")


if __name__ == "__main__":
    main()
