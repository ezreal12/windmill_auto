import json
import os
import urllib.request

TOKEN = os.environ["WINDMILL_TOKEN"]

flow_value = {
  "skip_if_stopped": False,
  "modules": [
    {
      "id": "step0_validate",
      "summary": "입력 검증 및 run_id 생성",
      "value": {
        "type": "script",
        "path": "f/research_pipeline/input_validator",
        "lang": "bun",
        "input_transforms": {
          "topic": {"type": "javascript", "expr": "flow_input.topic"},
          "keywords": {"type": "javascript", "expr": "flow_input.keywords ?? []"},
          "recipient_email": {"type": "javascript", "expr": "flow_input.recipient_email"},
          "sheets_id": {"type": "javascript", "expr": "flow_input.sheets_id"}
        }
      },
      "stop_after_if": {
        "expr": "results.step0_validate.is_valid === false",
        "skip_if_stopped": False,
        "error_message": "입력 검증 실패"
      }
    },
    {
      "id": "step1_queries",
      "summary": "LLM으로 검색 쿼리 생성",
      "value": {
        "type": "script",
        "path": "f/research_pipeline/query_generator",
        "lang": "bun",
        "input_transforms": {
          "topic": {"type": "javascript", "expr": "results.step0_validate.normalized_topic"},
          "keywords": {"type": "javascript", "expr": "results.step0_validate.keywords"},
          "num_queries": {"type": "javascript", "expr": "flow_input.num_sub_queries ?? 4"},
          "language": {"type": "javascript", "expr": "flow_input.report_language ?? 'Korean'"},
          "model": {"type": "javascript", "expr": "flow_input.llm_model ?? 'google/gemini-2.5-flash'"}
        }
      },
      "retry": {"constant": {"attempts": 2, "seconds": 5}},
      "timeout": 60
    },
    {
      "id": "step2_research",
      "summary": "병렬 웹 검색 및 콘텐츠 수집",
      "value": {
        "type": "forloopflow",
        "iterator": {"type": "javascript", "expr": "results.step1_queries.sub_queries"},
        "skip_failures": True,
        "parallel": True,
        "parallelism": 4,
        "skip_if_stopped": False,
        "modules": [
          {
            "id": "step2a_search",
            "summary": "SearXNG 검색",
            "value": {
              "type": "script",
              "path": "f/research_pipeline/search_web",
              "lang": "bun",
              "input_transforms": {
                "query": {"type": "javascript", "expr": "flow_input.iter.value"},
                "max_results": {"type": "javascript", "expr": "flow_input.max_results_per_query ?? 5"}
              }
            },
            "retry": {"constant": {"attempts": 3, "seconds": 5}},
            "timeout": 30,
            "continue_on_error": True
          },
          {
            "id": "step2b_extract",
            "summary": "콘텐츠 추출",
            "value": {
              "type": "script",
              "path": "f/research_pipeline/extract_content",
              "lang": "bun",
              "input_transforms": {
                "search_results": {"type": "javascript", "expr": "results.step2a_search"},
                "max_per_source": {"type": "static", "value": 5000}
              }
            },
            "retry": {"constant": {"attempts": 2, "seconds": 3}},
            "timeout": 60,
            "continue_on_error": True
          },
          {
            "id": "step2c_summarize",
            "summary": "소스별 LLM 요약",
            "value": {
              "type": "script",
              "path": "f/research_pipeline/summarize_chunk",
              "lang": "bun",
              "input_transforms": {
                "query": {"type": "javascript", "expr": "flow_input.iter.value"},
                "extracted_sources": {"type": "javascript", "expr": "results.step2b_extract"},
                "language": {"type": "javascript", "expr": "flow_input.report_language ?? 'Korean'"},
                "model": {"type": "javascript", "expr": "flow_input.llm_model ?? 'google/gemini-2.5-flash'"}
              }
            },
            "timeout": 60,
            "continue_on_error": True
          }
        ]
      }
    },
    {
      "id": "step3_aggregate",
      "summary": "모든 요약 통합 및 컨텍스트 생성",
      "value": {
        "type": "script",
        "path": "f/research_pipeline/aggregate_summaries",
        "lang": "bun",
        "input_transforms": {
          "loop_results": {"type": "javascript", "expr": "results.step2_research"},
          "topic": {"type": "javascript", "expr": "results.step0_validate.normalized_topic"}
        }
      }
    },
    {
      "id": "step4_report",
      "summary": "LLM 최종 보고서 생성",
      "value": {
        "type": "script",
        "path": "f/research_pipeline/generate_report",
        "lang": "bun",
        "input_transforms": {
          "context_text": {"type": "javascript", "expr": "results.step3_aggregate.context_text"},
          "sources": {"type": "javascript", "expr": "results.step3_aggregate.sources"},
          "topic": {"type": "javascript", "expr": "results.step0_validate.normalized_topic"},
          "keywords": {"type": "javascript", "expr": "results.step0_validate.keywords"},
          "run_id": {"type": "javascript", "expr": "results.step0_validate.run_id"},
          "language": {"type": "javascript", "expr": "flow_input.report_language ?? 'Korean'"},
          "audience": {"type": "javascript", "expr": "flow_input.report_audience ?? 'business stakeholders'"},
          "model": {"type": "javascript", "expr": "flow_input.llm_model ?? 'google/gemini-2.5-flash'"},
          "dry_run": {"type": "javascript", "expr": "flow_input.dry_run ?? false"}
        }
      },
      "retry": {"constant": {"attempts": 2, "seconds": 10}},
      "timeout": 180
    },
    {
      "id": "step5_deliver",
      "summary": "Gmail 전송 및 Google Sheets 기록 (병렬)",
      "value": {
        "type": "branchall",
        "branches": [
          {
            "summary": "Gmail 전송",
            "skip_failure": False,
            "modules": [
              {
                "id": "step5a_email",
                "summary": "Gmail 보고서 전송",
                "value": {
                  "type": "script",
                  "path": "f/research_pipeline/send_gmail",
                  "lang": "bun",
                  "input_transforms": {
                    "to_email": {"type": "javascript", "expr": "flow_input.recipient_email"},
                    "report": {"type": "javascript", "expr": "results.step4_report"},
                    "run_id": {"type": "javascript", "expr": "results.step0_validate.run_id"},
                    "dry_run": {"type": "javascript", "expr": "flow_input.dry_run ?? false"}
                  }
                },
                "retry": {"constant": {"attempts": 3, "seconds": 10}},
                "timeout": 60
              }
            ]
          },
          {
            "summary": "Google Sheets 기록",
            "skip_failure": False,
            "modules": [
              {
                "id": "step5b_sheets",
                "summary": "Google Sheets 행 추가",
                "value": {
                  "type": "script",
                  "path": "f/research_pipeline/append_sheets",
                  "lang": "bun",
                  "input_transforms": {
                    "sheets_id": {"type": "javascript", "expr": "flow_input.sheets_id"},
                    "sheets_tab": {"type": "javascript", "expr": "flow_input.sheets_tab ?? 'Reports'"},
                    "report": {"type": "javascript", "expr": "results.step4_report"},
                    "run_id": {"type": "javascript", "expr": "results.step0_validate.run_id"},
                    "dry_run": {"type": "javascript", "expr": "flow_input.dry_run ?? false"}
                  }
                },
                "retry": {"constant": {"attempts": 3, "seconds": 10}},
                "timeout": 60
              }
            ]
          }
        ]
      }
    }
  ],
  "failure_module": {
    "id": "failure",
    "value": {
      "type": "script",
      "path": "f/research_pipeline/notify_error",
      "lang": "bun",
      "input_transforms": {}
    }
  }
}

payload = {
  "path": "f/research_pipeline/main_flow",
  "summary": "Automated Research-to-Report Pipeline",
  "description": "주제를 받아 웹 검색 → 콘텐츠 추출 → LLM 보고서 생성 → Gmail + Sheets 전달",
  "value": flow_value,
  "schema": {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "type": "object",
    "properties": {
      "topic": {"type": "string", "minLength": 3, "maxLength": 500},
      "keywords": {"type": "array", "items": {"type": "string"}, "default": []},
      "num_sub_queries": {"type": "integer", "default": 4, "minimum": 2, "maximum": 8},
      "max_results_per_query": {"type": "integer", "default": 5, "minimum": 3, "maximum": 15},
      "report_language": {"type": "string", "default": "Korean"},
      "llm_model": {"type": "string", "default": "google/gemini-2.5-flash"},
      "recipient_email": {"type": "string", "format": "email"},
      "sheets_id": {"type": "string"},
      "sheets_tab": {"type": "string", "default": "Reports"},
      "dry_run": {"type": "boolean", "default": False}
    },
    "required": ["topic", "recipient_email", "sheets_id"]
  }
}

body = json.dumps(payload).encode("utf-8")
req = urllib.request.Request(
  "http://localhost:8000/api/w/admins/flows/update/f/research_pipeline/main_flow",
  data=body,
  headers={
    "Authorization": f"Bearer {TOKEN}",
    "Content-Type": "application/json"
  },
  method="POST"
)
try:
  with urllib.request.urlopen(req) as resp:
    print(f"Status: {resp.status}")
    print(resp.read().decode("utf-8"))
except urllib.error.HTTPError as e:
  print(f"HTTP Error: {e.code}")
  print(e.read().decode("utf-8"))
