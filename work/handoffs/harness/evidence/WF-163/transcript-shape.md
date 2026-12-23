# Transcript shape WF-163 reads (made-up skeleton: keys only, no real content)

One JSON object per line. Lines of any other `type` are ignored; a line that is not valid JSON is skipped.

```json
{"type":"user","sessionId":"s-1","timestamp":"2026-03-04T23:30:00Z","message":{"role":"user","content":"<command-name>/project-vision</command-name>\n<command-message>project-vision</command-message>\n<command-args></command-args>"}}
{"type":"user","sessionId":"s-1","timestamp":"2026-03-04T23:31:00Z","message":{"role":"user","content":"a typed answer"}}
{"type":"user","sessionId":"s-1","timestamp":"2026-03-04T23:32:00Z","message":{"role":"user","content":[{"type":"tool_result","content":"..."}]}}
{"type":"assistant","sessionId":"s-1","timestamp":"2026-03-04T23:33:00Z","message":{"role":"assistant","usage":{"input_tokens":100,"output_tokens":20},"content":[{"type":"tool_use","name":"Write","input":{"file_path":"/Users/alice/p/VISION.md","content":"..."}}]}}
```
