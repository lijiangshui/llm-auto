import argparse
from pathlib import Path

from openapi_parser import OpenAPIParser
from test_generator import TestGenerator


def main():
    parser = argparse.ArgumentParser(
        description="使用 LlamaIndex 读取 OpenAPI JSON 并生成 pytest 测试用例"
    )
    parser.add_argument(
        "openapi_file",
        nargs="?",
        type=str,
        default="openapi_example.json",
        help="OpenAPI 规范 JSON 文件路径 (默认: openapi_example.json)",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=str,
        default="test_api_generated.py",
        help="输出的 pytest 测试文件路径 (默认: test_api_generated.py)",
    )
    parser.add_argument(
        "-b",
        "--base-url",
        type=str,
        default=None,
        help="覆盖 OpenAPI 中的 base URL",
    )

    args = parser.parse_args()

    openapi_path = Path(args.openapi_file)
    if not openapi_path.exists():
        print(f"❌ 错误: 文件不存在 - {openapi_path}")
        return 1

    print(f"📖 使用 LlamaIndex 读取 OpenAPI 文件: {openapi_path}")
    try:
        api_parser = OpenAPIParser(openapi_path)
    except Exception as e:
        print(f"❌ 解析 OpenAPI 文件失败: {e}")
        return 1

    print(f"✅ API 标题: {api_parser.title}")
    print(f"✅ Base URL: {api_parser.base_url}")

    endpoints = api_parser.get_all_endpoints()
    print(f"📋 发现 {len(endpoints)} 个 API 端点:")
    for ep in endpoints:
        print(f"   - {ep['method']:6s} {ep['path']}  ({ep['summary']})")

    print()
    print("🔧 生成 pytest 测试用例...")
    generator = TestGenerator(
        api_parser,
        base_url=args.base_url,
    )
    test_code = generator.generate()

    output_path = Path(args.output)
    output_path.write_text(test_code, encoding="utf-8")

    print(f"✅ 测试用例已生成: {output_path}")
    print(f"📊 共生成 {len(endpoints)} 个端点的测试类")
    print()
    print("🚀 运行测试:")
    print(f"   pytest {output_path} -v")

    return 0


if __name__ == "__main__":
    exit(main())
