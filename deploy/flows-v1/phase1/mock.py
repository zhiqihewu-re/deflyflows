from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import json
class Mock(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def do_POST(self):
        req=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        import time
        msg=str(req.get('messages'))
        if 'slow-test' in msg:time.sleep(5)
        if 'hang-test' in msg:time.sleep(45)
        stream=req.get('stream')
        answer='flows-test-two' if 'probe-two' in str(req.get('messages')) else 'flows-test-one'
        def response(text,end):
            return dict(usage=dict(prompt_tokens=201000 if 'budget-test' in msg else 10, completion_tokens=2,total_tokens=201002 if 'budget-test' in msg else 12),id='chatcmpl-fixture',model='fixture',created=1,object='chat.completion.chunk' if stream else 'chat.completion',
                        choices=[dict(index=0,finish_reason=end,**{('delta' if stream else 'message'):dict(role='assistant',content=text)})])
        body=('data: '+json.dumps(response(answer,None))+'\n\ndata: '+json.dumps(response('','stop'))+'\n\ndata: [DONE]\n\n') if stream else json.dumps(response(answer,'stop'))
        self.send_response(200)
        self.send_header('Content-Type','text/event-stream' if stream else 'application/json')
        self.end_headers()
        self.wfile.write(body.encode())
ThreadingHTTPServer(('0.0.0.0',8080),Mock).serve_forever()
