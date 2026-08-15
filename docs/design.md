# mcp-launchcheck — Product Thesis and Design

## قرار الاختيار

المشروع المختار هو **mcp-launchcheck**: أداة CLI محلية ومفتوحة المصدر لتشخيص فشل تشغيل واتصال خوادم MCP عبر البيئات المختلفة، ثم إنتاج حزمة minimal reproduction منقحة وقابلة للتحقق بدل الاكتفاء برسالة خطأ غامضة.

القرار لا يبني MCP Inspector، ولا يعيد تنفيذ conformance suite، ولا يصبح proxy أو dashboard أو observability backend. إنه يركز على اللحظة السابقة على الاختبار العميق: **هل يمكن تشغيل الهدف أصلًا؟ وهل يمكن تفسير سبب فشل الاتصال في بيئة المستخدم؟**

## Project Thesis

> For MCP server developers and integrators who lose time debugging opaque startup and connectivity failures across WSL, Windows, Linux, Node, Python, stdio, and HTTP, **mcp-launchcheck** provides a safe local preflight and redacted reproduction bundle, unlike interactive inspectors and protocol-only conformance tools, by correlating command resolution, environment boundaries, transport reachability, handshake evidence, and deterministic remediation codes.

## الهوية

| الحقل | القرار |
|---|---|
| Name | `mcp-launchcheck` |
| Tagline | Diagnose MCP startup before it becomes a mystery. |
| Description | Safe, local-first preflight diagnostics and reproducible failure bundles for MCP servers. |
| Mission | تقليل الزمن بين فشل تشغيل MCP وفهم السبب القابل للإصلاح، دون تسريب الأسرار أو فرض خدمة خارجية. |
| Vision | أن يصبح launchcheck طبقة الفحص الأولى في دورة تطوير ونشر MCP، قبل Inspector وconformance وproduction observability. |
| Keywords | MCP, diagnostics, preflight, WSL, stdio, HTTP, reproducibility, developer experience, security |
| GitHub Topics | `mcp`, `model-context-protocol`, `developer-tools`, `diagnostics`, `cli`, `testing`, `reproducibility`, `security`, `wsl` |
| Branding | أداة هندسية هادئة: أزرق داكن، أصفر تحذيري، مخرجات نصية واضحة، لا dashboard ولا زخرفة تسويقية. |

تم فحص اسم `Alqudimi/mcp-launchcheck` عبر GitHub CLI ولم يوجد مستودع مطابق أو نتائج مشابهة قوية في البحث المختصر. هذا لا يساوي فحصًا قانونيًا للعلامة التجارية، ولذلك سيظل الاسم قابلًا للتغيير قبل الإصدار العام إذا ظهرت إشارة تعارض.

## المستخدم والوظيفة الأساسية

المستخدم الأساسي هو مطور MCP أو مهندس تكامل يشغل خادمًا محليًا عبر VS Code أو Cursor أو Claude أو أداة أخرى، ثم يرى `ENOENT` أو timeout أو فشل authorization أو اختلافًا بين بيئة الطرفية وبيئة المضيف. المهمة الأساسية هي الإجابة خلال أقل من دقيقة عن أربعة أسئلة: ما الذي حاول النظام تشغيله؟ في أي بيئة؟ في أي حد فاصل فشل؟ وما الدليل المنقح الذي يمكن إرساله إلى زميل أو إرفاقه بقضية؟

المسار الحرج هو: `init → validate → check → explain → bundle → verify`. الميزة القاتلة هي **سبب فشل قابل للتفسير مع حزمة إعادة إنتاج صغيرة لا تحتوي قيم الأسرار**.

## نطاق MVP

| الفئة | ما يدخل MVP |
|---|---|
| Must Have | YAML configuration versioned، command/path resolution، environment-name checks، cwd/root validation، stdio launch probe، HTTP reachability probe، structured reason codes، redacted stdout/stderr، deterministic JSON bundle، SHA-256 manifest، CLI exit codes، tests وCI. MCP initialize/health handshake مخطط لاحقًا وليس مثبتًا في 0.1.x. |
| Should Have | WSL/Windows boundary hints، Node/Python runtime diagnostics، remediation suggestions، SARIF summary، bundle verification، fixture servers محلية |
| Could Have | VS Code problem matcher، GitHub issue template export، matrix over multiple runtime profiles، plugin adapters للـhosts |
| Future | host-specific adapters، signed attestations، OpenTelemetry integration، remote team store، dashboard، automated side-effect tool calls |

لن ينفذ MVP أدوات MCP ذات side effects، ولن يقرأ قيم environment الحساسة، ولن يدعي أنه sandbox أو security scanner شامل.

## Architecture Decision Records

### ADR-001: Python CLI

**Context:** الحساب يملك أقوى إشارات Python، والبيئة تحتوي Python 3.12، والمشكلة cross-platform diagnostics تحتاج subprocess وfilesystem وnetwork primitives مستقرة.

**Decision:** Python 3.11+ مع `typer` لواجهة CLI، `pydantic`/`pydantic-settings` لعقود الإعداد، وSDK MCP الرسمي فقط لمسار handshake المحدود.

**Alternatives:** TypeScript/Node، Rust، أو shell-only. TypeScript قوي في MCP لكنه يضيف تعقيدًا لتشخيص Python/WSL؛ Rust غير مثبت ويزيد زمن التنفيذ؛ shell غير مناسب لعقود typed evidence.

**Trade-offs:** Python startup أبطأ من Rust، لكن سرعة الإقلاع ليست bottleneck للـpreflight، بينما سهولة الصيانة والاختبار أعلى للحساب.

### ADR-002: Modular Monolith with Ports and Adapters

**Context:** MVP يحتاج CLI وfilesystem وsubprocess وHTTP وMCP adapter، لكن لا يحتاج خدمات منفصلة.

**Decision:** Modular monolith بحدود Domain/Application/Adapters، مع ports واضحة لـ command resolver وprocess runner وHTTP probe وbundle writer.

**Alternatives:** Microservices، event-driven، dashboard/backend. مرفوضة لأنها تضيف infrastructure دون قيمة للمستخدم الأساسي.

### ADR-003: Local-first evidence

**Context:** traces وstderr قد تحتوي أسرارًا أو بيانات خاصة، والمصادر الرسمية تؤكد ضرورة سيطرة العميل على وجهة بيانات المراقبة.

**Decision:** التخزين محلي، لا network upload، redaction قبل الكتابة، manifest قابل للتحقق، وexplicit opt-in لأي مستقبل remote export.

### ADR-004: Explicit safe process boundary

**Context:** تشخيص stdio يحتاج تشغيل أمر حقيقي، لكن shell interpolation قد يسبب injection وتسريب environment.

**Decision:** configuration تستخدم `argv: [executable, arg1, ...]`، التشغيل بـ `shell=False`، working root محصور، environment allowlist بالأسماء والقيم المحلولة من process environment فقط، timeouts وحدود bytes.

### ADR-005: Deterministic reason codes

**Context:** النصوص الحرة صعبة المقارنة في CI وissues.

**Decision:** كل نتيجة تحمل `code`, `severity`, `phase`, `message`, `evidence_refs`, `remediation`; الرسالة البشرية قابلة للتحسين لكن code ثابت ضمن schema version.

### ADR-006: No automatic side-effect invocation

**Context:** MCP tools قد تنفذ كودًا أو تصل إلى بيانات، والمواصفة تطلب consent وتحذر من tool safety.

**Decision:** MVP يختبر launch وtransport فقط؛ initialize/health handshake وقراءة metadata المسموح بها مخططان لاحقًا. لا ينفذ `tools/call` تلقائيًا، ولا يعيد أي side effect أثناء replay أو bundle creation.

## المعمارية المنطقية

```mermaid
flowchart TD
  CLI[CLI adapter] --> APP[Check application service]
  APP --> CFG[Config validation]
  APP --> ENV[Environment inspector]
  APP --> RES[Command resolver]
  APP --> PROC[Safe process probe]
  APP --> HTTP[HTTP transport probe]
  APP -. planned .-> MCP[MCP handshake adapter]
  APP --> DIAG[Reason-code classifier]
  DIAG --> REDACT[Redaction boundary]
  REDACT --> BUNDLE[Evidence bundle writer]
  BUNDLE --> VERIFY[Manifest verifier]
  APP --> REPORT[Terminal JSON SARIF renderers]
  CFG --> DOMAIN[Typed domain models and policies]
  ENV --> DOMAIN
  RES --> DOMAIN
  PROC --> DOMAIN
  HTTP --> DOMAIN
  MCP --> DOMAIN
```

## عقود الواجهة العامة

### Configuration

```yaml
schema_version: 1
name: sample-server
transport:
  kind: stdio
  argv: [python, examples/fixture_server.py]
  cwd: .
  env_required: [PATH]
  timeout_seconds: 5
  max_output_bytes: 1048576
policy:
  allow_exec: true
  allow_network: false
  redact_patterns: ["TOKEN", "KEY", "SECRET", "PASSWORD"]
reports:
  directory: .launchcheck/runs
  formats: [terminal, json, sarif]
```

HTTP targets تستخدم `url` و`headers_env` بدل القيم السرية. لا تقبل الواجهة shell command string.

### Result contract

```json
{
  "schema_version": 1,
  "status": "FAIL",
  "target": "sample-server",
  "checks": [
    {
      "code": "COMMAND_NOT_RESOLVED",
      "severity": "error",
      "phase": "resolve",
      "message": "python3 is not resolvable in the host environment",
      "evidence_refs": ["environment.command_lookup"],
      "remediation": "Use an absolute executable path or configure the runtime in the same environment as the MCP host."
    }
  ],
  "bundle": {
    "path": ".launchcheck/runs/<run-id>",
    "manifest": "manifest.sha256"
  }
}
```

### Exit codes

| Code | Meaning |
|---:|---|
| 0 | All required checks passed |
| 2 | Invalid configuration or user input |
| 3 | Unsafe policy or denied operation |
| 4 | Target launch/transport/handshake failed |
| 5 | Internal persistence or unexpected error |

## Engineering contract

| Area | MVP target |
|---|---|
| Reliability | لا انهيار غير معالج؛ كل فشل خارجي يتحول إلى reason code وحزمة إن أمكن |
| Performance | بدء check خلال 1 ثانية دون target launch؛ timeout افتراضي 5 ثوانٍ لكل probe؛ حدود output 1 MiB |
| Security | shell=False، no secret values in reports، path containment، no automatic tools/call، no network by default for stdio |
| Compatibility | Python 3.11+، Linux أولًا مع فحوص WSL-friendly؛ Windows/macOS في التصميم لا في ادعاء التحقق الأولي |
| Maintainability | modules أقل من 200 سطر قدر الإمكان، ports، typed models، ADRs، no generic utils dumping ground |
| Reproducibility | fixtures محلية، timestamp غير مؤثر في digest canonicalization، stable ordering، clean checkout test |

## Failure matrix

| الحالة | Detect | Handle | Recover | Report |
|---|---|---|---|---|
| command missing | `which`/absolute path check | لا تشغل target | اقتراح runtime/path fix | `COMMAND_NOT_RESOLVED` |
| cwd missing/outside root | path validation | ارفض قبل التشغيل | اقترح root صحيح | `INVALID_WORKING_DIRECTORY` |
| timeout | bounded wait | terminate ثم kill بعد grace | لا retry تلقائيًا | `PROCESS_TIMEOUT` |
| non-zero exit | return code/stderr | redacted capture | لا تعيد side effects | `PROCESS_EXIT_FAILURE` |
| malformed JSON-RPC | parser/SDK error | أوقف handshake | bundle raw redacted frame | `HANDSHAKE_INVALID_MESSAGE` |
| HTTP DNS/connect failure | urllib timeout | لا تسرب headers | يقترح endpoint/network check | `HTTP_UNREACHABLE` |
| auth missing | header-name resolution | لا تطبع القيمة | يطلب env var name | `AUTH_ENV_MISSING` |
| output overflow | byte counter | truncate and terminate | لا تحفظ ما بعد الحد | `OUTPUT_LIMIT_EXCEEDED` |
| secret-like content | redaction scanner | replace with marker | mark bundle as redacted | `REDACTION_APPLIED` |
| bundle tampering | manifest verify | return false | no repair of evidence | `BUNDLE_DIGEST_MISMATCH` |

## Threat model مختصر

الأصول هي command arguments، environment metadata، stderr/stdout، HTTP endpoint metadata، protocol frames، وevidence bundles. التهديدات الأساسية هي command injection، تسريب tokens، unsafe path traversal، resource exhaustion، malicious target output، SSRF غير المقصود عبر HTTP، وتزييف evidence.

حدود الثقة هي configuration/user boundary، subprocess boundary، network boundary، parser boundary، وfilesystem report boundary. التخفيف يكون عبر argv-only، allowlists، root containment، timeouts، byte limits، redaction قبل persistence، عدم تسجيل headers، وعدم اعتبار target أو descriptions تعليمات موثوقة. الأداة ليست sandbox؛ يجب توضيح ذلك في README وSECURITY.md.

## معيار قبول MVP

يُعد الإصدار الحالي مقبولًا فقط إذا أمكن من checkout نظيف: تثبيت الحزمة، إنشاء fixture stdio وfixture HTTP محليين، تشغيل check ناجح، الحصول على فشل مصطنع لكل فئة أساسية، قراءة سبب واضح، التحقق من manifest، وتشغيل كل quality gates دون Docker أو خدمة خارجية. أما initialize/health handshake فهو معيار قبول للإصدار اللاحق.
