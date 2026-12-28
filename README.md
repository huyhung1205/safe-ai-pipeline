# Safe AI Pipeline

## Cấu trúc thư mục

```text
safe-ai-pipeline/
├── main.py                  # 1 lệnh chạy end-to-end
├── src/
│   ├── guard/               # S1
│   ├── redact/              # S3, S4
│   ├── audit/               # S3
│   ├── prompt/              # S7, S8
│   ├── runner/              # S2 (Gemma 4 & Qwen 3.5)
│   ├── validator/           # S9
│   └── qa/                  # S5, S6
├── prompts/                 # 3 versioned templates
├── schemas/                 # output_schema.json
├── samples/                 # 10 mẫu S4 (M01–M10) + 3 kịch bản demo
├── tests/                   # test_discount.py + test_validator.py
├── reports/                 # Tự động sinh bởi pipeline
└── README.md
```

## Chạy pipeline

```bash
python main.py
```
