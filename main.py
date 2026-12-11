
import re
import sys
import argparse
from pathlib import Path

from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError


# ============================================================
# KONFIGURASI
# ============================================================

BASE_DIR = Path(__file__).resolve().parent
NOMOR_FILE = BASE_DIR / "nomor.txt"

CAREEM_URL = (
    "https://auth.careem.com/login"
    "?clientId=af43a808-a6ce-4dd1-b980-ff990eac83ab"
    "&hideFB=false&showGoogle=true"
)

# Kode negara: kode telepon, nama negara
COUNTRY_CODES = {
    "1": ("United States", "US"),
    "7": ("Russia", "RU"),
    "20": ("Egypt", "EG"),
    "27": ("South Africa", "ZA"),
    "30": ("Greece", "GR"),
    "31": ("Netherlands", "NL"),
    "32": ("Belgium", "BE"),
    "33": ("France", "FR"),
    "34": ("Spain", "ES"),
    "36": ("Hungary", "HU"),
    "39": ("Italy", "IT"),
    "40": ("Romania", "RO"),
    "41": ("Switzerland", "CH"),
    "43": ("Austria", "AT"),
    "44": ("United Kingdom", "GB"),
    "45": ("Denmark", "DK"),
    "46": ("Sweden", "SE"),
    "47": ("Norway", "NO"),
    "48": ("Poland", "PL"),
    "49": ("Germany", "DE"),
    "51": ("Peru", "PE"),
    "52": ("Mexico", "MX"),
    "54": ("Argentina", "AR"),
    "55": ("Brazil", "BR"),
    "56": ("Chile", "CL"),
    "57": ("Colombia", "CO"),
    "60": ("Malaysia", "MY"),
    "61": ("Australia", "AU"),
    "62": ("Indonesia", "ID"),
    "63": ("Philippines", "PH"),
    "64": ("New Zealand", "NZ"),
    "65": ("Singapore", "SG"),
    "66": ("Thailand", "TH"),
    "81": ("Japan", "JP"),
    "82": ("South Korea", "KR"),
    "84": ("Vietnam", "VN"),
    "86": ("China", "CN"),
    "90": ("Turkey", "TR"),
    "91": ("India", "IN"),
    "92": ("Pakistan", "PK"),
    "94": ("Sri Lanka", "LK"),
    "98": ("Iran", "IR"),
    "212": ("Morocco", "MA"),
    "213": ("Algeria", "DZ"),
    "216": ("Tunisia", "TN"),
    "234": ("Nigeria", "NG"),
    "254": ("Kenya", "KE"),
    "255": ("Tanzania", "TZ"),
    "256": ("Uganda", "UG"),
    "880": ("Bangladesh", "BD"),
    "971": ("United Arab Emirates", "AE"),
    "972": ("Israel", "IL"),
    "966": ("Saudi Arabia", "SA"),
    "974": ("Qatar", "QA"),
    "977": ("Nepal", "NP"),
    "962": ("Jordan", "JO"),
}


# ============================================================
# MEMBACA DAN MEMVALIDASI NOMOR
# ============================================================

def normalize_number(raw):
    raw = raw.strip()

    if not raw:
        return None

    # Hanya menerima angka, spasi, tanda +, tanda kurung,
    # titik, dan tanda hubung.
    if not re.fullmatch(r"[+0-9\s().-]+", raw):
        return None

    digits = re.sub(r"\D", "", raw)

    if raw.startswith("+"):
        international = digits
    elif digits.startswith("00"):
        international = digits[2:]
    elif digits.startswith("0"):
        # Nomor lokal Indonesia: 08xxx menjadi 628xxx.
        international = "62" + digits[1:]
    else:
        international = digits

    if not 7 <= len(international) <= 15:
        return None

    return international


def detect_country(number):
    # Kode negara terpanjang diperiksa lebih dahulu.
    for code in sorted(COUNTRY_CODES, key=len, reverse=True):
        if number.startswith(code):
            name, iso = COUNTRY_CODES[code]
            national_number = number[len(code):]

            return {
                "code": code,
                "name": name,
                "iso": iso,
                "national": national_number,
                "international": "+" + number,
            }

    return None


def load_numbers():
    if not NOMOR_FILE.exists():
        NOMOR_FILE.write_text("", encoding="utf-8")
        print("[INFO] nomor.txt baru dibuat.")
        return []

    lines = NOMOR_FILE.read_text(
        encoding="utf-8-sig"
    ).splitlines()

    results = []
    seen = set()

    for line_number, line in enumerate(lines, start=1):
        if not line.strip():
            continue

        number = normalize_number(line)

        if not number:
            print(f"[INVALID] Baris {line_number}: {line}")
            continue

        if number in seen:
            print(f"[DUPLIKAT] {line}")
            continue

        country = detect_country(number)

        if not country:
            print(f"[TIDAK DIKENAL] {line}")
            continue

        seen.add(number)

        results.append({
            "number": number,
            "country": country,
            "line": line_number,
        })

    return results


# ============================================================
# MENAMPILKAN NOMOR
# ============================================================

def show_numbers(numbers):
    print("\n" + "=" * 55)
    print("          CAREEM PHONE TEST")
    print("=" * 55)

    print(f"Total nomor valid: {len(numbers)}\n")

    for index, item in enumerate(numbers, start=1):
        country = item["country"]

        print(
            f"[{index}] {country['international']} "
            f"| {country['name']} "
            f"| +{country['code']}"
        )

    print("=" * 55)


# ============================================================
# MEMILIH SATU NOMOR
# ============================================================

def choose_number(numbers):
    while True:
        choice = input(
            "\nPilih nomor yang ingin diuji (0 untuk keluar): "
        ).strip()

        if choice == "0":
            return None

        if not choice.isdigit():
            print("[ERROR] Masukkan angka pilihan.")
            continue

        index = int(choice) - 1

        if 0 <= index < len(numbers):
            return numbers[index]

        print("[ERROR] Nomor pilihan tidak tersedia.")


# ============================================================
# MEMBUKA HALAMAN CAREEM
# ============================================================

def find_phone_input(page):
    selectors = [
        'input[type="tel"]',
        'input[autocomplete="tel"]',
        'input[name*="phone" i]',
        'input[placeholder*="phone" i]',
        'input[placeholder*="mobile" i]',
    ]

    for selector in selectors:
        locator = page.locator(selector)

        for index in range(locator.count()):
            field = locator.nth(index)

            try:
                if field.is_visible() and field.is_enabled():
                    return field
            except Exception:
                pass

    return None


def try_select_country(page, country):
    code = country["code"]
    name = country["name"]
    iso = country["iso"]

    print("\n[INFO] Mencoba mendeteksi pilihan negara...")

    # Coba menemukan tombol pemilih negara.
    buttons = page.locator("button")

    for index in range(buttons.count()):
        button = buttons.nth(index)

        try:
            if not button.is_visible():
                continue

            text = (button.inner_text(timeout=1000) or "").strip()

            if (
                "+" in text
                or "country" in text.lower()
                or "select" in text.lower()
            ):
                button.click(timeout=1500)
                break

        except Exception:
            continue

    # Setelah dropdown terbuka, coba cari negara berdasarkan
    # nama atau kode telepon.
    candidates = [
        page.get_by_text(f"+{code}", exact=False),
        page.get_by_text(name, exact=False),
        page.get_by_text(iso, exact=True),
    ]

    for candidate_group in candidates:
        try:
            for index in range(candidate_group.count()):
                candidate = candidate_group.nth(index)

                if candidate.is_visible():
                    candidate.click(timeout=1500)
                    print(f"[OK] Pilihan negara: {name} (+{code})")
                    return True

        except Exception:
            continue

    print("[INFO] Pilihan negara belum dapat dipastikan otomatis.")
    return False


def open_careem(number_item, wait_before_close=True):
    country = number_item["country"]

    print("\n[INFO] Membuka Chrome dengan sesi sementara...")

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            channel="chrome",
            headless=False,
            args=[
                "--incognito",
                "--disable-notifications",
            ],
        )

        # Context baru tidak menggunakan cookie, sesi, atau
        # data profil Chrome utama.
        context = browser.new_context()

        page = context.new_page()

        print("[INFO] Membuka halaman Careem...")

        page.goto(
            CAREEM_URL,
            wait_until="domcontentloaded",
            timeout=60000,
        )

        try:
            page.wait_for_load_state(
                "networkidle",
                timeout=15000,
            )
        except PlaywrightTimeoutError:
            print("[INFO] Halaman masih memuat sebagian resource.")

        page.wait_for_timeout(2500)

        print("[INFO] Halaman Careem telah dibuka.")

        phone_field = find_phone_input(page)

        if phone_field is None:
            print(
                "\n[PERHATIAN] Kolom telepon belum ditemukan."
                "\nSilakan periksa tampilan halaman Careem."
            )
        else:
            country_selected = try_select_country(page, country)

            if not country_selected:
                print(
                    "\nSilakan pilih negara secara manual "
                    "di halaman Careem."
                )
                print(
                    f"Negara yang seharusnya dipilih: "
                    f"{country['name']} (+{country['code']})"
                )
                input("Tekan ENTER setelah negara dipilih...")

            # Isi hanya nomor nasional, karena kode negara
            # dipilih melalui kontrol negara.
            phone_field = find_phone_input(page)

            if phone_field is not None:
                phone_field.fill(country["national"])

                print("\n[OK] Nomor telah diisi.")
                print(f"Negara : {country['name']}")
                print(f"Kode   : +{country['code']}")
                print(f"Nomor  : {country['national']}")
            else:
                print("[ERROR] Kolom telepon tidak tersedia.")

        print("\n" + "=" * 55)
        print("PENGISIAN SELESAI")
        print("=" * 55)
        print("Script tidak mengeklik Continue.")
        print("Script tidak meminta atau mengambil OTP.")
        print("Silakan periksa halaman Careem secara manual.")
        print("")

        if wait_before_close:
            input("Tekan ENTER untuk menutup sesi Chrome...")

        context.close()
        browser.close()


# ============================================================
# MAIN
# ============================================================

def main():
    parser = argparse.ArgumentParser(description="CAREEM TEST TOOL")
    parser.add_argument(
        "--all",
        action="store_true",
        help="Isi semua nomor secara berurutan (opsi default).",
    )
    parser.add_argument(
        "--manual",
        action="store_true",
        help="Pilih satu nomor secara manual.",
    )
    args = parser.parse_args()

    print("\nCAREEM TEST TOOL")
    print("-" * 55)

    numbers = load_numbers()

    if not numbers:
        print("[ERROR] Tidak ada nomor valid di nomor.txt")
        print("Isi nomor.txt dengan satu nomor per baris.")
        input("\nTekan ENTER untuk keluar...")
        return

    show_numbers(numbers)

    if not args.manual:
        print("\n[INFO] Mode otomatis: memproses semua nomor berurutan.")

        for index, number_item in enumerate(numbers, start=1):
            print(
                f"\n[PROGRESS] Nomor {index}/{len(numbers)} "
                f"{number_item['country']['international']}"
            )

            try:
                open_careem(number_item, wait_before_close=False)
            except KeyboardInterrupt:
                print("\n[INFO] Program dihentikan pengguna.")
                return
            except Exception as error:
                print(f"[ERROR] Gagal memproses nomor: {error}")

        print("\n[SELESAI] Semua nomor telah diproses.")
        return

    selected = choose_number(numbers)

    if selected is None:
        print("Program dihentikan.")
        return

    try:
        open_careem(selected)
    except KeyboardInterrupt:
        print("\n[INFO] Program dihentikan pengguna.")
    except Exception as error:
        print(f"\n[ERROR] {type(error).__name__}: {error}")
        input("\nTekan ENTER untuk keluar...")


if __name__ == "__main__":
    main()
