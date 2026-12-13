import json
from verifier_guard import Guard


def main() -> None:
    guard = Guard()
    write = guard.execute_write(
        "write_note",
        {"path": "note.txt"},
        lambda: {"written": True},
    )
    external = guard.call_external(
        "ticket_api",
        lambda: {"status": "live"},
    )
    print(json.dumps({
        "write_mode": write["mode"],
        "external_status": external.get("status"),
        "summary": guard.get_summary(),
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
