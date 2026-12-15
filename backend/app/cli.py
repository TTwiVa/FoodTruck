import argparse


def main():
    parser = argparse.ArgumentParser(description="FoodTruck management")
    commands = parser.add_subparsers(required=True)
    commands.add_parser("create-admin")
    commands.add_parser("reset-admin-password")
    commands.add_parser("backup").add_argument("--output", required=True)
    commands.add_parser("check-db").add_argument("--path", required=True)
    parser.parse_args()
    parser.error("This command is not implemented in Phase 1")


if __name__ == "__main__":
    main()
