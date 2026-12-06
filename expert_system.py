#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Консольна експертна система первинного добору антивірусного рішення.

Лабораторна робота №2 з дисципліни «Системи штучного інтелекту».
Кулинич Дмитро Андрійович, група КН-2528Б.

Система працює за прямою логікою виведення на продукційних правилах:
усі правила зберігаються у зовнішньому JSON-файлі (knowledge_base.json),
а код лише інтерпретує їх: перевіряє умови, накопичує ваги та будує
рейтинг рішень. Жодних захардкоджених if-else для окремих продуктів.

Режими роботи:
  * інтерактивний (за замовчуванням) — запитання з варіантами відповідей;
  * --demo — три вбудовані профілі з гарним текстовим виводом;
  * --json — машинний (JSON) вивід результатів демонстраційних профілів;
  * --profile FILE — оцінити профіль із JSON-файлу.

Приклади:
  python expert_system.py
  python expert_system.py --demo
  python expert_system.py --demo --output results/demo_output.txt
  python expert_system.py --json
"""

from __future__ import annotations

import argparse
import json
import sys
import textwrap
from pathlib import Path
from typing import Any, Iterable

APP_TITLE = "ЕКСПЕРТНА СИСТЕМА ДОБОРУ АНТИВІРУСНОГО РІШЕННЯ"
APP_SUBTITLE = "Кулинич Дмитро Андрійович · група КН-2528Б · «Системи штучного інтелекту»"
VERSION = "1.0"
LINE_WIDTH = 74
MIN_RULES = 18

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_KB_PATH = BASE_DIR / "knowledge_base.json"


class KnowledgeBaseError(Exception):
    """Помилка читання або перевірки бази знань."""


class ProfileError(Exception):
    """Некоректний профіль користувача."""


# --------------------------------------------------------------------------- #
# Допоміжні функції
# --------------------------------------------------------------------------- #

def setup_console() -> None:
    """Увімкнути UTF-8 для консолі Windows, щоб коректно друкувати кирилицю."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            try:
                reconfigure(encoding="utf-8")
            except (ValueError, OSError):
                pass
    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.kernel32.SetConsoleOutputCP(65001)
        except Exception:  # pragma: no cover - залежить від середовища
            pass


def rule_line(width: int = LINE_WIDTH, char: str = "─") -> str:
    return char * width


def header_block(kb: dict[str, Any]) -> str:
    rules_count = len(kb["rules"])
    solutions_count = len(kb["solutions"])
    return "\n".join(
        [
            "═" * LINE_WIDTH,
            f"  {APP_TITLE}",
            f"  {APP_SUBTITLE}",
            f"  Версія {VERSION} · база знань: {kb['meta'].get('title', 'knowledge_base.json')}",
            f"  Правил: {rules_count} · рішень-кандидатів: {solutions_count}",
            "═" * LINE_WIDTH,
        ]
    )


def bar(percent: float, width: int = 20) -> str:
    """Смужка прогресу у відсотках."""
    filled = int(round(max(0.0, min(100.0, percent)) / 100 * width))
    return "█" * filled + "░" * (width - filled)


def wrap(text: str, width: int, indent: str) -> list[str]:
    return textwrap.wrap(
        text,
        width=width,
        initial_indent=indent,
        subsequent_indent=indent,
        break_long_words=False,
        break_on_hyphens=False,
    ) or [indent]


def points_label(value: int) -> str:
    """Правильна форма слова «бал» для числа (1 бал, 2 бали, 5 балів)."""
    number = abs(int(value))
    if number % 10 == 1 and number % 100 != 11:
        return "бал"
    if 2 <= number % 10 <= 4 and not 12 <= number % 100 <= 14:
        return "бали"
    return "балів"


# --------------------------------------------------------------------------- #
# Робота з базою знань
# --------------------------------------------------------------------------- #

def load_knowledge_base(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise KnowledgeBaseError(f"Файл бази знань не знайдено: {path}")
    try:
        with path.open("r", encoding="utf-8-sig") as fh:
            kb = json.load(fh)
    except json.JSONDecodeError as exc:
        raise KnowledgeBaseError(
            f"Некоректний JSON у файлі {path} (рядок {exc.lineno}, стовпець {exc.colno}): {exc.msg}"
        ) from exc
    validate_knowledge_base(kb)
    return kb


def validate_knowledge_base(kb: dict[str, Any]) -> None:
    """Перевірити структуру бази знань і узгодженість посилань."""
    for key in ("meta", "criteria_order", "criteria", "solutions", "rules"):
        if key not in kb:
            raise KnowledgeBaseError(f"У базі знань відсутній обов'язковий розділ '{key}'.")

    criteria: dict[str, Any] = kb["criteria"]
    solutions: dict[str, Any] = kb["solutions"]
    rules: list[dict[str, Any]] = kb["rules"]

    if len(rules) < MIN_RULES:
        raise KnowledgeBaseError(f"Правил має бути щонайменше {MIN_RULES}, знайдено {len(rules)}.")

    for criterion in kb["criteria_order"]:
        if criterion not in criteria:
            raise KnowledgeBaseError(f"Критерій '{criterion}' з criteria_order відсутній в описі критеріїв.")

    seen_ids: set[str] = set()
    for index, rule in enumerate(rules, start=1):
        missing = [f for f in ("id", "name", "weight", "conditions", "targets", "explanation") if f not in rule]
        if missing:
            raise KnowledgeBaseError(f"Правило №{index} не має полів: {', '.join(missing)}.")
        rule_id = str(rule["id"])
        if rule_id in seen_ids:
            raise KnowledgeBaseError(f"Повторюваний ідентифікатор правила: {rule_id}.")
        seen_ids.add(rule_id)
        if not isinstance(rule["weight"], int) or isinstance(rule["weight"], bool):
            raise KnowledgeBaseError(f"Правило {rule_id}: вага має бути цілим числом.")
        if rule["weight"] == 0:
            raise KnowledgeBaseError(f"Правило {rule_id}: вага не може дорівнювати нулю.")
        if not rule["conditions"]:
            raise KnowledgeBaseError(f"Правило {rule_id}: умови не можуть бути порожніми.")
        for criterion, allowed in rule["conditions"].items():
            if criterion not in criteria:
                raise KnowledgeBaseError(f"Правило {rule_id}: невідомий критерій '{criterion}'.")
            if not isinstance(allowed, list) or not allowed:
                raise KnowledgeBaseError(f"Правило {rule_id}: значення умови '{criterion}' має бути непорожнім списком.")
            option_keys = set(criteria[criterion]["options"])
            unknown = [value for value in allowed if value not in option_keys]
            if unknown:
                raise KnowledgeBaseError(
                    f"Правило {rule_id}: для критерію '{criterion}' невідомі значення {unknown}."
                )
        if not rule["targets"]:
            raise KnowledgeBaseError(f"Правило {rule_id}: список рішень не може бути порожнім.")
        unknown_targets = [target for target in rule["targets"] if target not in solutions]
        if unknown_targets:
            raise KnowledgeBaseError(f"Правило {rule_id}: невідомі рішення {unknown_targets}.")
        if not str(rule["explanation"]).strip():
            raise KnowledgeBaseError(f"Правило {rule_id}: пояснення не може бути порожнім.")

    for profile in kb.get("demo_profiles", []):
        validate_profile(kb, profile.get("profile", {}))


def validate_profile(kb: dict[str, Any], profile: dict[str, Any]) -> None:
    """Перевірити, що профіль містить усі критерії з допустимими значеннями."""
    criteria: dict[str, Any] = kb["criteria"]
    for criterion in kb["criteria_order"]:
        if criterion not in profile:
            raise ProfileError(f"У профілі відсутній критерій '{criterion}'.")
        meta = criteria[criterion]
        options = set(meta["options"])
        value = profile[criterion]
        if meta["type"] == "multi":
            if isinstance(value, str) or not isinstance(value, (list, tuple)):
                raise ProfileError(f"Критерій '{criterion}' має бути списком значень.")
            if not value:
                raise ProfileError(f"Критерій '{criterion}': оберіть хоча б одне значення.")
            unknown = [item for item in value if item not in options]
            if unknown:
                raise ProfileError(f"Критерій '{criterion}': недопустимі значення {unknown}.")
        else:
            if isinstance(value, (list, tuple)):
                raise ProfileError(f"Критерій '{criterion}' має містити одне значення.")
            if value not in options:
                raise ProfileError(f"Критерій '{criterion}': недопустиме значення {value!r}.")


# --------------------------------------------------------------------------- #
# Механізм логічного виведення
# --------------------------------------------------------------------------- #

def rule_matches(rule: dict[str, Any], profile: dict[str, Any]) -> bool:
    """Правило спрацьовує, якщо виконані ВСІ його умови.

    Для множинного критерію (risks) достатньо збігу хоча б одного значення.
    """
    for criterion, allowed in rule["conditions"].items():
        value = profile.get(criterion)
        if isinstance(value, (list, tuple, set)):
            if not set(value).intersection(allowed):
                return False
        elif value not in allowed:
            return False
    return True


def evaluate_profile(kb: dict[str, Any], profile: dict[str, Any]) -> dict[str, Any]:
    """Пряме виведення: накопичити бали, побудувати рейтинг, зібрати пояснення."""
    validate_profile(kb, profile)

    solutions: dict[str, Any] = kb["solutions"]
    totals: dict[str, int] = {solution_id: 0 for solution_id in solutions}
    fired_by_solution: dict[str, list[dict[str, Any]]] = {solution_id: [] for solution_id in solutions}
    fired_rules: list[dict[str, Any]] = []

    for rule in kb["rules"]:
        if not rule_matches(rule, profile):
            continue
        fired_rules.append(rule)
        for target in rule["targets"]:
            totals[target] += int(rule["weight"])
            fired_by_solution[target].append(rule)

    leader_score = max(totals.values()) if totals else 0
    ranking = []
    for solution_id, score in totals.items():
        percent = round(100.0 * score / leader_score, 1) if leader_score > 0 else 0.0
        ranking.append(
            {
                "id": solution_id,
                "name": solutions[solution_id]["name"],
                "vendor": solutions[solution_id]["vendor"],
                "license": solutions[solution_id]["license"],
                "score": score,
                "percent": percent,
                "matched_rules": len(fired_by_solution[solution_id]),
            }
        )

    ranking.sort(key=lambda item: (-item["score"], item["name"].lower()))
    winner = ranking[0] if ranking else None

    winner_rules: list[dict[str, Any]] = []
    if winner:
        winner_rules = sorted(
            fired_by_solution[winner["id"]],
            key=lambda item: (-int(item["weight"]), str(item["id"])),
        )

    return {
        "profile": profile,
        "ranking": ranking,
        "winner": winner,
        "fired_rules_total": len(fired_rules),
        "winner_rules": [
            {
                "id": rule["id"],
                "name": rule["name"],
                "weight": rule["weight"],
                "explanation": rule["explanation"],
            }
            for rule in winner_rules
        ],
    }


# --------------------------------------------------------------------------- #
# Текстовий вивід
# --------------------------------------------------------------------------- #

def describe_value(kb: dict[str, Any], criterion: str, value: Any) -> str:
    options = kb["criteria"][criterion]["options"]
    if isinstance(value, (list, tuple)):
        return ", ".join(options.get(item, str(item)) for item in value)
    return options.get(value, str(value))


def render_profile_answers(kb: dict[str, Any], profile: dict[str, Any]) -> list[str]:
    lines = ["Відповіді профілю:"]
    for criterion in kb["criteria_order"]:
        label = kb["criteria"][criterion]["label"]
        lines.append(f"  • {label:<26} {describe_value(kb, criterion, profile[criterion])}")
    return lines


def render_ranking(result: dict[str, Any], top_n: int) -> list[str]:
    ranking = result["ranking"]
    top = ranking[: max(1, top_n)]
    total = len(ranking)
    lines = [
        f"Рейтинг рішень (top-{len(top)} із {total}):",
        f"  {'№':<3}{'Рішення':<34}{'Бали':>6}{'%':>8}   Відповідність",
    ]
    for place, item in enumerate(top, start=1):
        lines.append(
            f"  {place:<3}{item['name']:<34}{item['score']:>6}{item['percent']:>8.1f}   {bar(item['percent'])}"
        )
    return lines


def render_winner(result: dict[str, Any], kb: dict[str, Any]) -> list[str]:
    winner = result["winner"]
    if winner is None:
        return ["Переможця не визначено."]
    solution = kb["solutions"][winner["id"]]
    lines = [
        f"ПЕРЕМОЖЕЦЬ: {winner['name']}",
        f"  Виробник: {solution['vendor']}",
        f"  Ліцензія: {solution['license']}",
        f"  Розгортання: {solution['deployment']}",
        f"  Підсумок: {winner['score']} {points_label(winner['score'])} ({winner['percent']:.1f}% від лідера), "
        f"спрацювало правил: {winner['matched_rules']}",
        "",
        "  Чому саме це рішення:",
    ]
    lines.extend(wrap(solution["summary"], LINE_WIDTH - 4, "    "))
    return lines


def render_rules(result: dict[str, Any]) -> list[str]:
    rules = result["winner_rules"]
    if not rules:
        return ["Для переможця не спрацювало жодного правила."]
    total = sum(int(rule["weight"]) for rule in rules)
    lines = [
        f"Спрацьовані правила для переможця ({len(rules)}, сумарний внесок {total:+d}):"
    ]
    for rule in rules:
        sign = f"{int(rule['weight']):+d}"
        lines.append(f"  [{sign:>3}] {rule['id']} · {rule['name']}")
        lines.extend(wrap(str(rule["explanation"]), LINE_WIDTH - 6, "        "))
    return lines


def render_result_block(
    kb: dict[str, Any],
    result: dict[str, Any],
    index: int,
    total: int,
    top_n: int,
) -> str:
    profile_meta = result.get("meta", {})
    title = profile_meta.get("title") or f"Профіль {index}"
    lines = [
        "",
        rule_line(char="═"),
        f"ПРОФІЛЬ {index}/{total} · {title}",
        rule_line(char="═"),
    ]
    description = profile_meta.get("description")
    if description:
        lines.extend(wrap(description, LINE_WIDTH, ""))
        lines.append("")
    lines.extend(render_profile_answers(kb, result["profile"]))
    lines.append("")
    lines.extend(render_ranking(result, top_n))
    lines.append("")
    lines.extend(render_winner(result, kb))
    lines.append("")
    lines.extend(render_rules(result))
    lines.append("")
    lines.append(rule_line())
    return "\n".join(lines)


def render_demo(kb: dict[str, Any], results: list[dict[str, Any]], top_n: int) -> str:
    chunks = [header_block(kb), "", f"Режим: демонстраційний · профілів: {len(results)}", ""]
    for index, result in enumerate(results, start=1):
        chunks.append(render_result_block(kb, result, index, len(results), top_n))
    chunks.append("")
    chunks.append("ЗВЕДЕННЯ ПО ДЕМО-ПРОФІЛЯХ")
    chunks.append(rule_line())
    width = max(len(result["meta"]["title"]) for result in results) + 2
    for index, result in enumerate(results, start=1):
        winner = result["winner"]
        chunks.append(
            f"  {index}. {result['meta']['title']:<{width}} → {winner['name']} "
            f"({winner['score']} {points_label(winner['score'])}, {winner['percent']:.1f}%)"
        )
    chunks.append("")
    chunks.append("Відсоток відповідності показано відносно рішення-лідера рейтингу.")
    chunks.append("Оцінки мають рекомендаційний характер і не замінюють пілотного тестування.")
    return "\n".join(chunks)


# --------------------------------------------------------------------------- #
# JSON-вивід
# --------------------------------------------------------------------------- #

def result_to_json(kb: dict[str, Any], result: dict[str, Any], top_n: int) -> dict[str, Any]:
    winner = result["winner"]
    profile_meta = result.get("meta", {})
    ranking = result["ranking"]
    return {
        "profile_id": profile_meta.get("id"),
        "title": profile_meta.get("title"),
        "profile": result["profile"],
        "winner": {
            "id": winner["id"],
            "name": winner["name"],
            "score": winner["score"],
            "percent": winner["percent"],
        },
        "top": [
            {
                "place": place,
                "id": item["id"],
                "name": item["name"],
                "score": item["score"],
                "percent": item["percent"],
                "matched_rules": item["matched_rules"],
            }
            for place, item in enumerate(ranking[: max(1, top_n)], start=1)
        ],
        "ranking": ranking,
        "fired_rules": result["winner_rules"],
        "knowledge_base": {
            "rules": len(kb["rules"]),
            "solutions": len(kb["solutions"]),
            "criteria": len(kb["criteria"]),
        },
    }


# --------------------------------------------------------------------------- #
# Інтерактивний режим
# --------------------------------------------------------------------------- #

def prompt_single(kb: dict[str, Any], criterion: str, number: int, total: int) -> str:
    meta = kb["criteria"][criterion]
    option_items = list(meta["options"].items())
    print(f"\n[{number}/{total}] {meta['label']}", file=sys.stderr)
    print(f"      {meta['prompt']}", file=sys.stderr)
    for index, (_, label) in enumerate(option_items, start=1):
        print(f"        {index}) {label}", file=sys.stderr)
    while True:
        raw = input("      Ваш вибір [1]: ").strip()
        if not raw:
            return option_items[0][0]
        if raw.isdigit() and 1 <= int(raw) <= len(option_items):
            return option_items[int(raw) - 1][0]
        print("      Некоректний номер, спробуйте ще раз.", file=sys.stderr)


def prompt_multi(kb: dict[str, Any], criterion: str, number: int, total: int) -> list[str]:
    meta = kb["criteria"][criterion]
    option_items = list(meta["options"].items())
    print(f"\n[{number}/{total}] {meta['label']}", file=sys.stderr)
    print(f"      {meta['prompt']}", file=sys.stderr)
    for index, (_, label) in enumerate(option_items, start=1):
        print(f"        {index}) {label}", file=sys.stderr)
    while True:
        raw = input("      Номери через кому [1]: ").strip()
        if not raw:
            return [option_items[0][0]]
        parts = [part.strip() for part in raw.replace(";", ",").split(",") if part.strip()]
        if parts and all(part.isdigit() and 1 <= int(part) <= len(option_items) for part in parts):
            chosen = []
            for part in parts:
                key = option_items[int(part) - 1][0]
                if key not in chosen:
                    chosen.append(key)
            return chosen
        print("      Введіть номери варіантів через кому, наприклад: 1,3", file=sys.stderr)


def collect_profile_interactive(kb: dict[str, Any]) -> dict[str, Any]:
    print(header_block(kb))
    print()
    print("Інтерактивний режим: дайте відповіді на запитання про мережу організації.")
    print("Натисніть Enter, щоб прийняти значення за замовчуванням (варіант 1).")
    criteria = kb["criteria_order"]
    profile: dict[str, Any] = {}
    for number, criterion in enumerate(criteria, start=1):
        if kb["criteria"][criterion]["type"] == "multi":
            profile[criterion] = prompt_multi(kb, criterion, number, len(criteria))
        else:
            profile[criterion] = prompt_single(kb, criterion, number, len(criteria))
    return profile


# --------------------------------------------------------------------------- #
# Командний рядок
# --------------------------------------------------------------------------- #

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="expert_system.py",
        description="Експертна система первинного добору антивірусного рішення для комп'ютерної мережі.",
        epilog=(
            "Приклади:\n"
            "  python expert_system.py\n"
            "  python expert_system.py --demo\n"
            "  python expert_system.py --demo --output results/demo_output.txt\n"
            "  python expert_system.py --json\n"
            "  python expert_system.py --profile my_profile.json --json"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--kb", metavar="FILE", default=str(DEFAULT_KB_PATH),
                        help="шлях до JSON-файлу бази знань (за замовчуванням knowledge_base.json)")
    parser.add_argument("--demo", action="store_true",
                        help="запустити три демонстраційні профілі")
    parser.add_argument("--json", action="store_true",
                        help="вивести результати демо-профілів у форматі JSON")
    parser.add_argument("--profile", metavar="FILE",
                        help="оцінити профіль із JSON-файлу (об'єкт із 8 критеріями)")
    parser.add_argument("--top", type=int, default=3, metavar="N",
                        help="скільки рішень показувати в рейтингу (за замовчуванням 3)")
    parser.add_argument("--output", metavar="FILE",
                        help="додатково зберегти результат у файл UTF-8")
    parser.add_argument("--list-rules", action="store_true",
                        help="показати всі правила бази знань і вийти")
    parser.add_argument("--version", action="version", version=f"%(prog)s {VERSION}")
    return parser


def load_profile_file(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise ProfileError(f"Файл профілю не знайдено: {path}")
    try:
        with path.open("r", encoding="utf-8-sig") as fh:
            data = json.load(fh)
    except json.JSONDecodeError as exc:
        raise ProfileError(f"Некоректний JSON у файлі профілю {path}: {exc.msg}") from exc
    if isinstance(data, dict) and "profile" in data and isinstance(data["profile"], dict):
        data = data["profile"]
    if not isinstance(data, dict):
        raise ProfileError("Файл профілю має містити JSON-об'єкт із критеріями.")
    return data


def render_rule_list(kb: dict[str, Any]) -> str:
    lines = [header_block(kb), "", f"Правила бази знань ({len(kb['rules'])}):", ""]
    for rule in kb["rules"]:
        conditions = "; ".join(
            f"{kb['criteria'][key]['label']}: {', '.join(values)}"
            for key, values in rule["conditions"].items()
        )
        names = ", ".join(kb["solutions"][target]["name"] for target in rule["targets"])
        lines.append(f"  {rule['id']} [{int(rule['weight']):+d}] {rule['name']}")
        lines.append(f"      Умова: {conditions}")
        lines.append(f"      Рішення: {names}")
    return "\n".join(lines)


def main(argv: Iterable[str] | None = None) -> int:
    setup_console()
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    if args.top < 1:
        parser.error("--top має бути додатним числом")

    try:
        kb = load_knowledge_base(Path(args.kb))
    except KnowledgeBaseError as exc:
        print(f"Помилка бази знань: {exc}", file=sys.stderr)
        return 2

    if args.list_rules:
        print(render_rule_list(kb))
        return 0

    top_n = min(args.top, len(kb["solutions"]))
    output_text = ""

    try:
        if args.profile:
            profile = load_profile_file(Path(args.profile))
            result = evaluate_profile(kb, profile)
            result["meta"] = {"id": "custom", "title": "Профіль користувача", "description": None}
            if args.json:
                payload = {
                    "application": APP_TITLE,
                    "version": VERSION,
                    "generated_by": kb["meta"].get("author"),
                    "profiles": [result_to_json(kb, result, top_n)],
                }
                output_text = json.dumps(payload, ensure_ascii=False, indent=2)
            else:
                output_text = "\n".join(
                    [
                        header_block(kb),
                        "",
                        "Режим: оцінка профілю з файлу",
                        render_result_block(kb, result, 1, 1, top_n),
                    ]
                )
        elif args.json or args.demo:
            results = []
            for demo in kb.get("demo_profiles", []):
                result = evaluate_profile(kb, demo["profile"])
                result["meta"] = demo
                results.append(result)
            if not results:
                raise KnowledgeBaseError("У базі знань немає demo_profiles для запуску демонстрації.")
            if args.json:
                payload = {
                    "application": APP_TITLE,
                    "version": VERSION,
                    "generated_by": kb["meta"].get("author"),
                    "knowledge_base": kb["meta"].get("title"),
                    "profiles": [result_to_json(kb, result, top_n) for result in results],
                }
                output_text = json.dumps(payload, ensure_ascii=False, indent=2)
            else:
                output_text = render_demo(kb, results, top_n)
        else:
            profile = collect_profile_interactive(kb)
            result = evaluate_profile(kb, profile)
            result["meta"] = {"id": "interactive", "title": "Профіль користувача", "description": None}
            output_text = render_result_block(kb, result, 1, 1, top_n)
    except (ProfileError, KnowledgeBaseError) as exc:
        print(f"Помилка: {exc}", file=sys.stderr)
        return 2
    except (KeyboardInterrupt, EOFError):
        print("\nРоботу перервано користувачем.", file=sys.stderr)
        return 130

    print(output_text)

    if args.output:
        output_path = Path(args.output)
        if not output_path.is_absolute():
            output_path = (Path.cwd() / output_path).resolve()
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(output_text + "\n", encoding="utf-8", newline="\n")
        print(f"\nРезультат збережено у файл: {output_path}", file=sys.stderr)

    return 0


if __name__ == "__main__":
    sys.exit(main())
