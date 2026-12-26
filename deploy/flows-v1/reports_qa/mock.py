from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import json,re,os
live=os.environ.get("REVIEW_FIXTURE")=="1"
key="11111111-1111-4111-b111-111111111111"

class Mock(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def send(self, data):
        body=data if isinstance(data,bytes) else json.dumps(dict(code=0,data=data)).encode()
        self.send_response(200)
        self.send_header("Content-Length",str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def do_GET(self):
        assert live and self.headers["X-API-Key"]=="isolated-fixture-only"
        if self.path.endswith("/pdf"):
            return self.send(b"%PDF-1.4\nfixture")
        self.send(dict(task_id=key,status="completed",three_section_source="new_chain",
                       overall_status="fail",issue_count=1,gap_count=0,partial=False))
    def do_POST(self):
        if self.path=="/api/integration/submit":
            assert live and self.headers["X-API-Key"]=="isolated-fixture-only"
            assert b"%PDF-" in self.rfile.read(int(self.headers["Content-Length"]))
            assert not getattr(Mock, "submitted", False)
            Mock.submitted=True
            return self.send(dict(task_id=key,payload_files=1,skipped_items=[]))
        req=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        stream=req.get('stream')
        tools={t['function']['name']:t['function'] for t in req.get('tools',[])}
        msgs=req['messages']
        used=[c['function']['name'] for m in msgs for c in m.get('tool_calls',[])]
        last=next((str(m.get('content')) for m in reversed(msgs) if m.get('role')=='tool'), '')
        print('tools',list(tools),'used',used,'last',last[:270] if used else '-',flush=True)
        call=None
        answer='Sandbox fixture.'
        if 'task' in tools and 'task' not in used:
            assert 'reports' in str(tools['task'])
            call=('task',dict(prompt='reports 真实审查 probe.pdf' if live else '请通过 reports 沙箱测试当前附件 probe.pdf，返回两个文件路径',subagent_type='reports',description='reports sandbox'))
        elif 'task' not in tools and 'reports_sandbox' in tools and not used:
            call=('reports_review',dict(filename='probe.pdf',action='submit')) if live else ('reports_sandbox',dict(filename='probe.pdf'))
        elif used and 'task' not in tools:
            answer=last
        elif used and 'present_files' not in used:
            files=list(dict.fromkeys(re.findall(r'/mnt/user-data/outputs/reports-(?:sandbox|review)-[a-f0-9-]+\.(?:pdf|json)',last)))
            if len(files)==2:call=('present_files',dict(filepaths=files))
        def response(final=False):
            m={'role':'assistant','content':'' if call or final else answer}
            if call and not final:
                m['tool_calls']=[dict(index=0,id='call_'+call[0],type='function',function=dict(name=call[0],arguments=json.dumps(call[1])))]
            end=('tool_calls' if call else 'stop') if final or not stream else None
            return dict(id='chatcmpl-fixture',model='fixture',created=1,object='chat.completion.chunk' if stream else 'chat.completion',
                        choices=[dict(index=0,finish_reason=end,**{('delta' if stream else 'message'):m})])
        body=('data: '+json.dumps(response())+'\n\ndata: '+json.dumps(response(True))+'\n\ndata: [DONE]\n\n') if stream else json.dumps(response())
        self.send_response(200)
        self.send_header('Content-Type','text/event-stream' if stream else 'application/json')
        self.end_headers()
        self.wfile.write(body.encode())
ThreadingHTTPServer(('0.0.0.0',8080),Mock).serve_forever()
