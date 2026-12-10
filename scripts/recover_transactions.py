"""List or explicitly roll back interrupted multi-file content updates."""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from xc.file_transactions import inspect, pending, rollback


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT)
    parser.add_argument('--data-dir', type=Path)
    sub = parser.add_subparsers(dest='action', required=True)
    sub.add_parser('list')
    check = sub.add_parser('inspect')
    check.add_argument('id')
    check.add_argument('--allow-relocation', action='store_true')
    revert = sub.add_parser('rollback')
    revert.add_argument('id')
    revert.add_argument('--apply', action='store_true')
    revert.add_argument('--allow-relocation', action='store_true')
    args = parser.parse_args()
    root = args.root.resolve()
    data = args.data_dir.resolve() if args.data_dir else root / 'data'
    directory = data / 'file-transactions'
    try:
        if args.action == 'list':
            transactions = pending(directory)
            if not transactions:
                print('没有未完成的文件事务。')
            for identifier, state in transactions:
                print(identifier, state)
            return 0
        _, entries = inspect(root, directory, args.id, allow_relocation=args.allow_relocation)
        labels = {'original': '原始状态', 'changed_by_transaction': '可恢复原件', 'conflict': '外部变更，需人工核对'}
        for name, state, _, _ in entries:
            print(f'{name}：{labels[state]}')
        if args.action == 'rollback' and args.apply:
            conflicts = rollback(root, directory, args.id, allow_relocation=args.allow_relocation)
            if conflicts:
                print('以下文件保留了外部修改，事务仍需处理：' + ', '.join(conflicts), file=sys.stderr)
                return 1
            print('事务已回滚。')
        elif args.action == 'rollback':
            print('仅预览；添加 --apply 才会回滚。')
        return 0
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f'事务检查失败：{error}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
