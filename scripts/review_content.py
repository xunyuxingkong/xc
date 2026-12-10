"""在命令行检查和审核现有 ProposalService 提案。"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from xc.proposals import ProposalService


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-dir', type=Path, default=ROOT / 'data')
    sub = parser.add_subparsers(dest='action', required=True)
    sub.add_parser('list')
    stage = sub.add_parser('stage', help='预检提案 JSON；使用 --apply 保存到审核队列')
    stage.add_argument('file', type=Path)
    stage.add_argument('--apply', action='store_true')
    for command in ('inspect', 'approve', 'reject', 'reconcile'):
        item = sub.add_parser(command)
        item.add_argument('id')
        if command != 'inspect':
            item.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    service = ProposalService(ROOT, args.data_dir / 'review-queue')
    try:
        if args.action == 'list':
            for proposal in service.records():
                print(proposal['id'], proposal['status'], proposal['title'])
        elif args.action == 'stage':
            from tempfile import TemporaryDirectory
            document = json.loads(args.file.read_text(encoding='utf-8-sig'))
            # Preflight uses a temporary queue and never writes to knowledge or the real queue.
            with TemporaryDirectory() as temporary:
                draft = ProposalService(ROOT, Path(temporary))
                identifier = draft.stage(document['title'], document['files'])
                _, diff, errors = draft.inspect(identifier)
            print(diff)
            if errors:
                raise ValueError('\n'.join(errors))
            print('校验通过')
            if args.apply:
                print('已加入审核队列：' + service.stage(document['title'], document['files']))
        elif args.action == 'reconcile':
            state = service.reconciliation(args.id)
            print('核对结果：' + ('待审核' if state == 'draft' else '已写入'))
            if args.apply:
                print('提案状态已更新：' + service.reconcile(args.id))
            else:
                print('仅预览；添加 --apply 才会更新状态。')
        elif args.action == 'reject':
            proposal = service.get(args.id)
            print(f"{proposal['id']} {proposal['status']} {proposal['title']}")
            if proposal['status'] != 'draft':
                raise ValueError('只能退回待审核提案')
            if args.apply:
                service.reject(args.id)
                print('已退回')
            else:
                print('预览完成；添加 --apply 执行操作。')
        else:
            proposal, diff, errors = service.inspect(args.id)
            print(f"{proposal['id']} {proposal['status']} {proposal['title']}")
            print(diff)
            if errors:
                raise ValueError('\n'.join(errors))
            if args.action == 'approve' and args.apply:
                service.approve(args.id)
                print('已写入')
            elif args.action != 'inspect':
                print('预览完成；添加 --apply 执行操作。')
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as error:
        print(f'操作失败：{error}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
