import json
from submit_form_tool import run_submit_form


def main():
    result = run_submit_form("input_data.json")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()