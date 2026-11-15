# -*- coding: utf-8 -*-
"""
mimic_sync.py - проверка и докачка MIMIC-CXR (DICOM) по SHA256SUMS.txt.

Шаг 1. Проверка базы:

    python mimic_sync.py check <корень_базы> <SHA256SUMS.txt> [--out ПАПКА]

  * проходит по всей базе и смотрит, какие файлы есть на диске;
  * для каждого файла из SHA256SUMS.txt считает SHA-256;
  * битые файлы и недокачанные временные хвосты AWS CLI удаляет;
  * пишет ПАПКА\\to_download.txt - список отсутствующих и битых файлов
    (относительные пути, по одному в строке).

Шаг 2. Докачка по списку через AWS CLI:

    python mimic_sync.py download <корень_базы> <SHA256SUMS.txt> --s3 s3://... [--out ПАПКА]

  * для каждого файла из to_download.txt вызывает "aws s3 cp";
  * каждый скачанный файл сразу проверяет по SHA-256, при ошибке повторяет;
  * то, что скачать не удалось, пишет в ПАПКА\\failed.txt.

Уже проверенные файлы запоминаются в ПАПКА\\verified_cache.tsv, поэтому
повторный запуск check не пересчитывает их хеши (если файл не менялся).

Рассчитано на Python 3.8 (Windows 7) и AWS CLI v1, установленную через pip
в тот же Python.
"""

import argparse
import concurrent.futures as cf
import hashlib
import locale
import os
import re
import shutil
import subprocess
import sys
import time

CHUNK = 4 * 1024 * 1024
CACHE_NAME = "verified_cache.tsv"
LIST_NAME = "to_download.txt"
FAILED_NAME = "failed.txt"

HEX64 = re.compile(r"^[0-9a-fA-F]{64}$")
# AWS CLI качает во временный файл "<имя>.<8 hex-символов>" и потом переименовывает.
# Если закачка оборвалась, такой хвост остаётся на диске.
AWS_TEMP = re.compile(r"^(.+)\.[0-9a-fA-F]{8}$")

IS_WIN = os.name == "nt"


# ----------------------------------------------------------------------------
# Общие функции
# ----------------------------------------------------------------------------

def clean_path(p):
    # В cmd.exe "E:\" превращается в аргумент E:"  - убираем лишние кавычки.
    return os.path.abspath(p.strip().strip('"'))


def norm(rel):
    """Ключ для сравнения путей: в Windows регистр букв не важен."""
    return rel.lower() if IS_WIN else rel


def rel_to_local(root, rel):
    return os.path.join(root, *rel.split("/"))


def fmt_size(n):
    for unit in ("Б", "КБ", "МБ", "ГБ", "ТБ"):
        if n < 1024 or unit == "ТБ":
            return "%.1f %s" % (n, unit) if unit != "Б" else "%d Б" % n
        n /= 1024.0


def fmt_time(sec):
    sec = int(sec)
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    if h:
        return "%d ч %02d мин" % (h, m)
    if m:
        return "%d мин %02d с" % (m, s)
    return "%d с" % s


def term_width():
    # В cmd Windows 7 окно по умолчанию 80 символов; строка длиннее ширины
    # переносится, и "\r" перестаёт перезаписывать её на месте.
    try:
        return max(40, shutil.get_terminal_size((80, 25)).columns - 1)
    except Exception:  # noqa
        return 79


def status(msg):
    """Строка прогресса, перезаписывается на месте."""
    w = term_width()
    sys.stdout.write("\r" + msg[:w].ljust(w))
    sys.stdout.flush()


def clear_status():
    sys.stdout.write("\r" + " " * term_width() + "\r")


def end_status():
    sys.stdout.write("\n")
    sys.stdout.flush()


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            block = f.read(CHUNK)
            if not block:
                break
            h.update(block)
    return h.hexdigest()


def read_sums(path, root):
    """Читает SHA256SUMS.txt -> {относительный_путь: sha256}."""
    sums = {}
    bad_lines = 0
    with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split(None, 1)
            if len(parts) != 2 or not HEX64.match(parts[0]):
                bad_lines += 1
                continue
            digest, rel = parts
            rel = rel.strip().lstrip("*").replace("\\", "/")
            while rel.startswith("./"):
                rel = rel[2:]
            sums[rel] = digest.lower()
    if bad_lines:
        print("  Внимание: пропущено строк неизвестного формата: %d" % bad_lines)

    # Сам файл сумм, если он вдруг указан в списке, не проверяем.
    try:
        own = os.path.relpath(path, root).replace("\\", "/")
        for rel in list(sums):
            if norm(rel) == norm(own):
                del sums[rel]
    except ValueError:
        pass  # файл сумм на другом диске
    return sums


def load_cache(path):
    """{rel: (size, mtime_ns, sha256)} из кеша проверенных файлов."""
    cache = {}
    if not os.path.isfile(path):
        return cache
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            parts = line.rstrip("\r\n").split("\t")
            if len(parts) != 4:
                continue  # строка, оборванная при аварийной остановке
            size, mtime, digest, rel = parts
            try:
                cache[rel] = (int(size), int(mtime), digest)
            except ValueError:
                continue
    return cache


def write_list(path, items):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        for item in items:
            f.write(item + "\n")
    os.replace(tmp, path)


class CacheWriter(object):
    """Дописывает проверенные файлы в кеш, периодически сбрасывая на диск."""

    def __init__(self, path):
        self.f = open(path, "a", encoding="utf-8", newline="\n")
        self.last_flush = time.time()

    def add(self, rel, size, mtime_ns, digest):
        self.f.write("%d\t%d\t%s\t%s\n" % (size, mtime_ns, digest, rel))
        if time.time() - self.last_flush > 5:
            self.f.flush()
            self.last_flush = time.time()

    def close(self):
        self.f.close()


def run_parallel(func, items, workers):
    """
    Выполняет func(item) в пуле потоков и отдаёт (item, result, error) по мере
    готовности. В работе держится не больше workers*2 задач, чтобы не забивать
    память сотнями тысяч задач. wait() с таймаутом нужен, чтобы в Windows
    работал Ctrl+C.
    """
    it = iter(items)
    pending = {}
    ex = cf.ThreadPoolExecutor(max_workers=workers)
    try:
        def fill():
            while len(pending) < workers * 2:
                try:
                    item = next(it)
                except StopIteration:
                    return
                pending[ex.submit(func, item)] = item

        fill()
        while pending:
            done, _ = cf.wait(list(pending), timeout=0.5,
                              return_when=cf.FIRST_COMPLETED)
            for fut in done:
                item = pending.pop(fut)
                try:
                    yield item, fut.result(), None
                except Exception as e:  # noqa
                    yield item, None, e
            fill()
    finally:
        for fut in pending:
            fut.cancel()
        ex.shutdown(wait=True)


def safe_remove(path, dry_run):
    if dry_run:
        return True
    try:
        os.remove(path)
        return True
    except OSError as e:
        print("\n  Не удалось удалить %s: %s" % (path, e))
        return False


# ----------------------------------------------------------------------------
# check
# ----------------------------------------------------------------------------

def scan_tree(root, skip_dirs):
    """Все файлы под root -> {norm(rel): (rel, size, mtime_ns)}."""
    found = {}
    stack = [(root, "")]
    t0 = time.time()
    last = 0
    while stack:
        d, prefix = stack.pop()
        try:
            it = os.scandir(d)
        except OSError as e:
            print("\n  Не удалось прочитать папку %s: %s" % (d, e))
            continue
        with it:
            for entry in it:
                rel = prefix + entry.name
                try:
                    if entry.is_dir(follow_symlinks=False):
                        if os.path.normcase(entry.path) not in skip_dirs:
                            stack.append((entry.path, rel + "/"))
                    elif entry.is_file(follow_symlinks=False):
                        st = entry.stat(follow_symlinks=False)
                        found[norm(rel)] = (rel, st.st_size, st.st_mtime_ns)
                except OSError as e:
                    print("\n  Ошибка доступа к %s: %s" % (entry.path, e))
        if time.time() - last > 1:
            last = time.time()
            status("  Найдено файлов: %d (%s)" % (len(found), fmt_time(last - t0)))
    status("  Найдено файлов: %d (%s)" % (len(found), fmt_time(time.time() - t0)))
    end_status()
    return found


def cmd_check(args):
    root = clean_path(args.root)
    sums_path = clean_path(args.sums)
    out = clean_path(args.out)
    if not os.path.isdir(root):
        sys.exit("Ошибка: нет папки базы: %s" % root)
    if not os.path.isfile(sums_path):
        sys.exit("Ошибка: нет файла с суммами: %s" % sums_path)
    os.makedirs(out, exist_ok=True)
    dry = args.dry_run

    print("База:          %s" % root)
    print("Файл сумм:     %s" % sums_path)
    print("Отчёты в:      %s" % out)
    if dry:
        print("РЕЖИМ ПРОВЕРКИ БЕЗ УДАЛЕНИЯ (--dry-run)")
    print()

    print("[1/4] Читаю список контрольных сумм...")
    sums = read_sums(sums_path, root)
    print("  Файлов в списке: %d" % len(sums))
    if not sums:
        sys.exit("Ошибка: в файле сумм не найдено ни одной записи.")

    print("[2/4] Прохожу по базе...")
    skip = set()
    if os.path.normcase(out).startswith(os.path.join(os.path.normcase(root), "")):
        skip.add(os.path.normcase(out))  # папку с отчётами не сканируем
    found = scan_tree(root, skip)

    # Кеш: загружаем и сразу сжимаем (оставляем только актуальные записи).
    cache_path = os.path.join(out, CACHE_NAME)
    cache = load_cache(cache_path)
    cache = dict((r, v) for r, v in cache.items() if r in sums)
    write_list(cache_path, ["%d\t%d\t%s\t%s" % (v[0], v[1], v[2], r)
                            for r, v in sorted(cache.items())])

    ok_cached = 0
    missing = []
    to_hash = []
    for rel in sorted(sums):
        info = found.get(norm(rel))
        if info is None:
            missing.append(rel)
            continue
        disk_rel, size, mtime = info
        c = cache.get(rel)
        if c and c[0] == size and c[1] == mtime and c[2] == sums[rel]:
            ok_cached += 1
        else:
            to_hash.append((rel, disk_rel, size, mtime))

    # Файлы на диске, которых нет в списке сумм.
    expected = set(norm(r) for r in sums)
    try:
        own_key = norm(os.path.relpath(sums_path, root).replace("\\", "/"))
    except ValueError:
        own_key = None
    temps, extras = [], []
    for key, (disk_rel, size, mtime) in found.items():
        if key in expected or key == own_key:
            continue
        m = AWS_TEMP.match(key)
        if m and m.group(1) in expected:
            temps.append(disk_rel)
        else:
            extras.append(disk_rel)
    temps.sort()
    extras.sort()

    for disk_rel in temps:
        safe_remove(rel_to_local(root, disk_rel), dry)

    total_bytes = sum(x[2] for x in to_hash)
    print("[3/4] Считаю SHA-256: %d файлов, %s (уже проверено ранее: %d)"
          % (len(to_hash), fmt_size(total_bytes), ok_cached))

    def hash_one(item):
        rel, disk_rel, size, mtime = item
        return sha256_file(rel_to_local(root, disk_rel))

    bad = []  # (rel, причина)
    ok_new = 0
    done_bytes = 0
    t0 = time.time()
    last = 0
    writer = CacheWriter(cache_path)
    interrupted = False
    try:
        n = 0
        for item, digest, err in run_parallel(hash_one, to_hash, args.hash_workers):
            rel, disk_rel, size, mtime = item
            n += 1
            done_bytes += size
            if err is None and digest == sums[rel]:
                ok_new += 1
                writer.add(rel, size, mtime, digest)
            else:
                reason = ("ошибка чтения: %s" % err) if err else ("sha256 %s" % digest)
                bad.append((rel, reason))
                safe_remove(rel_to_local(root, disk_rel), dry)
            now = time.time()
            if now - last > 1 or n == len(to_hash):
                last = now
                speed = done_bytes / max(now - t0, 0.001)
                eta = (total_bytes - done_bytes) / speed if speed > 0 else 0
                status("  %d/%d файлов, %s из %s, %.0f МБ/с, битых %d, осталось ~%s"
                       % (n, len(to_hash), fmt_size(done_bytes), fmt_size(total_bytes),
                          speed / 1048576.0, len(bad), fmt_time(eta)))
    except KeyboardInterrupt:
        interrupted = True
    finally:
        writer.close()
    end_status()
    if interrupted:
        print("\nОстановлено по Ctrl+C. Проверенные файлы сохранены в кеше,")
        print("при следующем запуске проверка продолжится с того же места.")
        return 130

    print("[4/4] Записываю результаты...")
    bad_rels = [r for r, _ in bad]
    download = sorted(set(missing) | set(bad_rels))
    list_path = os.path.join(out, LIST_NAME)
    write_list(list_path, download)
    write_list(os.path.join(out, "bad_files.txt"),
               ["%s\t%s\tожидалось %s" % (r, why, sums[r]) for r, why in bad])
    write_list(os.path.join(out, "missing_files.txt"), missing)
    write_list(os.path.join(out, "extra_files.txt"), extras)
    write_list(os.path.join(out, "aws_temp_files.txt"), temps)

    ok_total = ok_cached + ok_new
    note = "  (НЕ удалены: --dry-run)" if dry else "  (удалены)"
    report = [
        "Проверка MIMIC-CXR  %s" % time.strftime("%Y-%m-%d %H:%M:%S"),
        "База:       %s" % root,
        "Файл сумм:  %s" % sums_path,
        "",
        "Файлов в списке сумм:        %d" % len(sums),
        "В порядке (sha256 совпала):  %d  (из кеша %d, проверено сейчас %d)"
        % (ok_total, ok_cached, ok_new),
        "Отсутствуют на диске:        %d" % len(missing),
        "Битые:                       %d%s" % (len(bad), note if bad else ""),
        "Хвосты недокачки AWS CLI:    %d%s" % (len(temps), note if temps else ""),
        "Лишние (нет в списке сумм):  %d  -> extra_files.txt, не трогал" % len(extras),
        "",
        "К докачке:                   %d  -> %s" % (len(download), list_path),
    ]
    write_list(os.path.join(out, "check_report.txt"), report)
    print()
    print("\n".join(report[4:]))
    if not download:
        print("\nВсе файлы на месте, контрольные суммы совпадают.")
    return 0


# ----------------------------------------------------------------------------
# download
# ----------------------------------------------------------------------------

def decode(b):
    enc = locale.getpreferredencoding(False) or "utf-8"
    return b.decode(enc, "replace")


def cmd_download(args):
    root = clean_path(args.root)
    sums_path = clean_path(args.sums)
    out = clean_path(args.out)
    list_path = clean_path(args.list) if args.list else os.path.join(out, LIST_NAME)
    s3 = args.s3.strip().strip('"').rstrip("/")
    if not s3.startswith("s3://"):
        sys.exit("Ошибка: --s3 должен начинаться с s3:// (сейчас: %s)" % s3)
    if not os.path.isdir(root):
        sys.exit("Ошибка: нет папки базы: %s" % root)
    if not os.path.isfile(list_path):
        sys.exit("Ошибка: нет списка на докачку: %s\nСначала запустите шаг check." % list_path)
    os.makedirs(out, exist_ok=True)

    sums = read_sums(sums_path, root)
    with open(list_path, "r", encoding="utf-8-sig") as f:
        wanted = [l.strip().replace("\\", "/") for l in f if l.strip()]
    unknown = [r for r in wanted if r not in sums]
    if unknown:
        print("Внимание: %d путей из списка нет в файле сумм, пропускаю (первый: %s)"
              % (len(unknown), unknown[0]))
    todo = [r for r in wanted if r in sums]

    print("База:          %s" % root)
    print("Источник S3:   %s" % s3)
    print("Список:        %s (%d файлов)" % (list_path, len(todo)))
    print("Потоков:       %d, попыток на файл: %d" % (args.workers, args.retries))
    print()
    if not todo:
        print("Качать нечего.")
        return 0

    aws = [sys.executable, "-m", "awscli"]
    extra = args.aws_extra.split() if args.aws_extra else []
    if args.profile:
        extra += ["--profile", args.profile]

    try:
        p = subprocess.run(aws + ["--version"], stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT)
    except OSError as e:
        sys.exit("Ошибка запуска AWS CLI: %s" % e)
    if p.returncode != 0:
        sys.exit("AWS CLI не запускается из этого Python (%s):\n%s\n"
                 "Установите её в этот же Python: %s -m pip install awscli"
                 % (sys.executable, decode(p.stdout).strip(), sys.executable))
    print("AWS CLI:       %s" % decode(p.stdout).strip())
    print("Пример команды: aws s3 cp %s/%s %s" % (s3, todo[0], rel_to_local(root, todo[0])))
    print()

    def download_one(rel):
        local = rel_to_local(root, rel)
        expected = sums[rel]
        last_err = ""
        for attempt in range(1, args.retries + 1):
            # Файл мог докачаться при прошлом запуске - тогда не качаем заново.
            if os.path.isfile(local):
                if sha256_file(local) == expected:
                    st = os.stat(local)
                    return (st.st_size, st.st_mtime_ns, expected)
                os.remove(local)
            d = os.path.dirname(local)
            if not os.path.isdir(d):
                os.makedirs(d, exist_ok=True)
            cmd = aws + ["s3", "cp", s3 + "/" + rel, local, "--only-show-errors"] + extra
            p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            if p.returncode != 0:
                lines = [l for l in decode(p.stdout).strip().splitlines() if l.strip()]
                last_err = "aws код %d: %s" % (p.returncode, lines[-1] if lines else "")
            elif not os.path.isfile(local):
                last_err = "aws завершился без ошибки, но файла нет"
            else:
                if sha256_file(local) == expected:
                    st = os.stat(local)
                    return (st.st_size, st.st_mtime_ns, expected)
                last_err = "sha256 не совпала после скачивания"
                os.remove(local)
            if attempt < args.retries:
                time.sleep(min(60, 5 * attempt))
        raise RuntimeError(last_err)

    writer = CacheWriter(os.path.join(out, CACHE_NAME))
    failed = []
    done_ok = 0
    done_bytes = 0
    t0 = time.time()
    n = 0
    interrupted = False
    try:
        for rel, res, err in run_parallel(download_one, todo, args.workers):
            n += 1
            if err is None:
                size, mtime, digest = res
                writer.add(rel, size, mtime, digest)
                done_ok += 1
                done_bytes += size
            else:
                failed.append(rel)
                clear_status()
                print("  НЕ СКАЧАН: %s  (%s)" % (rel, err))
            el = max(time.time() - t0, 0.001)
            rate = n / el
            status("  %d/%d, скачано %d (%s, %.1f МБ/с), ошибок %d, осталось ~%s"
                   % (n, len(todo), done_ok, fmt_size(done_bytes),
                      done_bytes / el / 1048576.0, len(failed),
                      fmt_time((len(todo) - n) / rate) if rate > 0 else "?"))
    except KeyboardInterrupt:
        interrupted = True
    finally:
        writer.close()
    end_status()

    failed_path = os.path.join(out, FAILED_NAME)
    if interrupted:
        print("\nОстановлено по Ctrl+C. Скачано и проверено: %d." % done_ok)
        print("Запустите check ещё раз - он быстро (по кешу) составит новый список.")
        return 130
    write_list(failed_path, sorted(failed))
    print()
    print("Скачано и проверено: %d из %d" % (done_ok, len(todo)))
    if failed:
        print("Не удалось скачать:  %d  -> %s" % (len(failed), failed_path))
        print("Повторить только их:")
        print('  python mimic_sync.py download "%s" "%s" --s3 %s --list "%s"'
              % (root, sums_path, s3, failed_path))
        return 1
    print("Все файлы из списка скачаны, контрольные суммы совпадают.")
    return 0


# ----------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(
        description="Проверка и докачка MIMIC-CXR по SHA256SUMS.txt через AWS CLI.")
    sub = ap.add_subparsers(dest="command")

    def common(p):
        p.add_argument("root", help="корень базы (папка, где лежит SHA256SUMS.txt)")
        p.add_argument("sums", help="путь к SHA256SUMS.txt")
        p.add_argument("--out", default="mimic_work",
                       help="папка для списков, отчётов и кеша (по умолчанию .\\mimic_work)")

    pc = sub.add_parser("check", help="проверить базу и составить список на докачку")
    common(pc)
    pc.add_argument("--hash-workers", type=int, default=1,
                    help="потоков для подсчёта хешей. Для внешнего HDD лучше 1, "
                         "для SSD можно 4 (по умолчанию 1)")
    pc.add_argument("--dry-run", action="store_true",
                    help="ничего не удалять, только показать и составить список")

    pd = sub.add_parser("download", help="докачать файлы из списка через AWS CLI")
    common(pd)
    pd.add_argument("--s3", required=True,
                    help="путь к корню датасета в S3 - тот же, что в вашей команде aws s3 sync")
    pd.add_argument("--list", default=None,
                    help="список на докачку (по умолчанию <out>\\to_download.txt)")
    pd.add_argument("--workers", type=int, default=8,
                    help="сколько файлов качать параллельно (по умолчанию 8)")
    pd.add_argument("--retries", type=int, default=3,
                    help="попыток на файл (по умолчанию 3)")
    pd.add_argument("--profile", default=None, help="профиль AWS CLI, если не default")
    pd.add_argument("--aws-extra", default=None,
                    help='доп. параметры для aws s3 cp, например --aws-extra="--request-payer requester"')

    args = ap.parse_args()
    try:
        if args.command == "check":
            return cmd_check(args)
        if args.command == "download":
            return cmd_download(args)
    except KeyboardInterrupt:
        print("\nОстановлено по Ctrl+C.")
        return 130
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
