"""校验共享 Vault、题库及引用。"""
from catalog import ROOT
from validation import ValidationService


def main():
    result = ValidationService(ROOT).validate()
    if result.errors:
        print("\n".join(result.errors))
        print(f"校验失败：{len(result.errors)} 项")
        return 1
    print(f"校验通过：{len(result.classes)} 个分类、{len(result.nodes)} 个知识节点、"
          f"{len(result.formulas)} 个公式、{len(result.methods)} 个方法、{len(result.questions)} 道题。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
