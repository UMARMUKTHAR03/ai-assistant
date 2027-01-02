"""Exact bounded indefinite integral and separate five-kind authenticated receipts."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from fractions import Fraction
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event,Thread
from unittest import TestCase
from unittest.mock import Mock,patch
from uuid import uuid4
import json,random,subprocess
import httpx
from app import Chat,ThreadingHTTPServer,ReplyCancelled
from backend import polynomial_integral as i,polynomial_derivative as d,tool_registry as t,current_clock,math_solver,storage,delegated_tasks,intent_planner
from backend.accounts import Accounts
from backend.assistant_state import AssistantUnavailable
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from tests.browser_workspace_entry import Quiet
from tests.test_polynomial_derivative import literal

EN='Integrate 3x^2 - 4x + 5'
TA='தொகையிடு: (1/2)x^8 - x/2'
ANSWER='x^3 − 2x^2 + 5x + C'

def uid():return str(uuid4())

class IntegralTests(TestCase):
    def test_exact_results_power_rule_and_ninth_degree_constant(self):
        self.assertIn('**Integral:** `'+ANSWER+'`',i.solve(i.parse(EN)))
        self.assertIn('**தொகையீடு:** `(1/18)x^9 − (1/4)x^2 + C`',i.solve(i.parse(TA)))
        for msg,wanted in [('Integrate x^8','(1/9)x^9 + C'),('Integrate 12/7','(12/7)x + C'),('Integrate x^0','x + C'),('Integrate x^8-x^8','C'),('Integrate 0x⁸ + 2x⁴','(2/5)x^5 + C'),('Integrate .25x^3 - 1.5x','(1/16)x^4 − (3/4)x^2 + C'),('Integrate 1/3*x^2 + (2/3)x**2','(1/3)x^3 + C'),('Integrate 2 x with respect to x step by step','x^2 + C'),('Integrate −x³ + 4×x − 7','−(1/4)x^4 + 2x^2 − 7x + C'),('Integrate x² ÷ 2','(1/6)x^3 + C'),('Integrate -x^0','−x + C'),('Integrate 8x^7 + 9x^8','x^9 + x^8 + C')]:
            with self.subTest(msg=msg):
                answer=i.solve(i.parse(msg));self.assertIn('**Integral:** `'+wanted+'`',answer);self.assertEqual(answer.count(' + C'),0 if wanted=='C' else 1)
        out=i.solve(i.parse('Integrate x^0 + x^3 - x^3 + 5'));self.assertIn('∫ (x^0) dx',out);self.assertIn('∫ (x^3) dx',out);self.assertIn('∫ (−x^3) dx',out);self.assertIn('(k+1)·Q[k+1] = P[k]',out)

    def test_420_seeded_exact_coefficients_and_inverse(self):
        rng=random.Random(843111)
        for j in range(420):
            items=[(Fraction(rng.randrange(-15,16),rng.randrange(1,9)),rng.randrange(9)) for _ in range(rng.randrange(1,9))]
            raw=''.join((('-' if c<0 else '') if idx==0 else (' - ' if c<0 else ' + '))+literal(c,k,idx+j) for idx,(c,k) in enumerate(items));msg=('தொகையிடு: ' if j%2 else 'Integrate ')+raw
            self.assertLessEqual(len(msg),i.MAX_QUERY);q=i.parse(msg);self.assertIsNotNone(q,msg);source,steps,p,integral=i.antiderivative(q.expression)
            expected=tuple(sum((c for c,n in items if n==k),Fraction(0)) for k in range(9));expected_i=(Fraction(0),)+tuple(sum((c/Fraction(n+1) for c,n in items if n==k-1),Fraction(0)) for k in range(1,10))
            self.assertEqual([(x.coefficient,x.degree) for x in source],items);self.assertEqual(p,expected,msg);self.assertEqual(integral,expected_i,msg);self.assertEqual(len(integral),10);self.assertEqual(integral[0],0)
            self.assertEqual([(x.coefficient,x.degree) for x in steps],[(c/(n+1),n+1) for c,n in items]);self.assertEqual(tuple((k+1)*integral[k+1] for k in range(9)),p);self.assertLessEqual(len(i.solve(q).encode()),8192)

    def test_refusal_including_bounds_differentials_and_ordinary_software_js_parity(self):
        bad=['Integrate '+x for x in ('1/2x','x^-1','x⁻¹','x^1.5','x^9','x⁹','θ^2','πx^2','θ x^2','½x^2','x′','∂x/∂t','K^2','ſ^3','sin θ','cos θ','sin(x)','sqrt(x)','x(x+1)','(x+1)^2','2x/3','x/y','x*y','x^2 + y','X^2','x^2=4','x^2 at x=1','x^2 with respect to y','x^2 from 0 to 1','x from 0 to 1','from 0 to 1 x^2','from x=0 to x=1 x^2','0 to 1 x^2','x dx','2 x dy','2 dx','dy','x^2 dx','∫x^2 dx','∬x^2 dx','by parts x^2','x by parts','xdx','xdy','x d x','x dθ','from a to b x^2','x from a to b','-x from 0 to 1','x over [0,1]','over 0 to 1','by u-substitution x^2','x using u-substitution','x^2 and upload','x^2; execute()','0/0','(1/0)x','x++x','x--x','x+','https://example.invalid','this equation','the attached polynomial','this attached equation','the selected expression','the selected file','this attachment','1234567890123x','0.123456789012x',' + '.join(['x']*17))]
        bad+=['தொகையிடு: sin(x)','Integrate','∫x^2 dx','∬x^2 dx','∫_0^1 x^2 dx']
        ordinary=['Integrate GitHub with ChatTPG','Integrate the attached file into our app','Integrate function with API','Integrate DX with ChatTPG','Integrate the function from the method','Integrate between two services','Integrate 2 databases','Integrate these images','Integrate from GitHub to ChatTPG','Integrate over our roadmap','Integrate XDX with ChatTPG','How do I integrate x^2?','What is integral of x^2?','Explain integration','Do not integrate x^2','Differentiate x^2','Solve 2x+5=13','Find integration tutorials on the web']
        valid=[EN,TA,'Integrate 2 x with respect to x step by step','Integrate\u00a0x^3','Integrate x**8','Integrate x⁰']
        invalid_bounds=['Integrate x^2\n then explain','Integrate '+'9'*180,'Integrate x\u200b^2','Integrate\u200bx^2']
        for m in bad:
            with self.subTest(m=m):self.assertTrue(i.matches(m));q=i.parse(m);self.assertIsNotNone(q,m);self.assertIn('விடையை ஊகிக்கவில்லை' if q.tamil else 'No answer was guessed',i.solve(q),m)
        for m in ordinary:self.assertFalse(i.matches(m),m);self.assertIsNone(i.parse(m),m)
        for m in invalid_bounds:self.assertTrue(i.matches(m),m);self.assertIsNone(i.parse(m),m)
        self.assertEqual(i.antiderivative('999999999999x^8')[3][9],Fraction(999999999999,9))
        expr=' + '.join('x/'+n for n in ['999999999989','999999999937','999999999929','999999999893','999999999883'])
        with self.assertRaises(d.Unsupported):i.antiderivative(expr)
        xs=valid+bad+invalid_bounds+ordinary
        script='global.window=global;'+Path('web/js/math-derivative.js').read_text()+Path('web/js/math-integral.js').read_text()+'console.log(JSON.stringify('+json.dumps(xs,ensure_ascii=False)+'.map(x=>[localIntegralIntent(x),localIntegralBounded(x)])))'
        out=json.loads(subprocess.check_output(['node','-e',script],text=True));self.assertEqual([x[0] for x in out],[i.matches(x) for x in xs]);self.assertTrue(all(row[1] for row in out[:len(valid)+len(bad)]));self.assertTrue(all(not row[1] for row in out[len(valid)+len(bad):len(valid)+len(bad)+len(invalid_bounds)]))

    def test_broker_scope_and_two_unchanged_nonexecution_surfaces(self):
        request=t.prepare(t.INTEGRAL,EN);scope=t.TurnScope('__draft__',uid(),'General')
        answer=t.execute(request,scope,current=lambda:True);self.assertIn(ANSWER,answer.answer);self.assertEqual(answer.sources,())
        for kw in ('has_project_id','has_files','has_personal_provider','has_shared_provider','has_voice','has_visual','plan','study','edit','reuse','context_consent','personalized','has_temporary_context'):
            with self.assertRaises(t.ToolRejected):t.authorize(request,replace(scope,**{kw:True}))
        with self.assertRaises(t.ToolRejected):t.authorize(replace(request,arguments=i.Query(False,'5x')),scope)
        with self.assertRaises(t.ToolRejected):t.bind_legacy(EN,integral_query=i.Query(False,'5x'))
        with self.assertRaises(t.ToolRejected):t.bind_legacy(EN,derivative_query=d.parse('Differentiate x^2'),integral_query=request.arguments)
        with patch.object(i,'solve',side_effect=AssertionError('stale work must not run')),self.assertRaises(t.ToolCancelled):t.execute(request,scope,current=lambda:False)
        states=iter((True,False))
        with self.assertRaises(t.ToolCancelled):t.execute(request,scope,current=lambda:next(states))
        with patch.object(i,'solve',return_value='த'*3000),self.assertRaises(t.ToolRejected):t.execute(request,scope,current=lambda:True)
        self.assertIs(delegated_tasks.CAPABILITY,t.ALGEBRA);self.assertEqual([c['id'] for c in intent_planner.capability_projection()['capabilities']],['local.current_clock','local.exact_algebra'])

    def test_real_chat_pending_cancel_session_lock_and_direct_protection(self):
        from tests.test_delegated_tasks import COMMAND,OWNER,SESSION
        with TemporaryDirectory() as folder,patch('app.find_sources',side_effect=AssertionError('no web')):
            adapter=MockAdapter();adapter.reply=Mock(side_effect=AssertionError('no model'));chat=Chat(Path(folder)/'local.sqlite3',adapter);resolved={};q=i.parse(EN);rid=uid()
            with self.assertRaises(AssistantUnavailable):chat.turn(EN,thread_id='__draft__',request_id=uid(),generation=0)
            result=chat.turn(EN,integral_query=q,thread_id='__draft__',request_id=rid,generation=0,resolved_thread=resolved);tid=resolved['id'];self.assertEqual(result[0]['requestId'],rid);self.assertIn(ANSWER,result[-1]['content']);self.assertNotIn('sources',result[-1])
            with storage.connect(chat.database) as db:self.assertEqual(set(db.execute('SELECT client_turn,role FROM messages WHERE client_turn=?',('integral:'+rid,)).fetchall()),{('integral:'+rid,'user'),('integral:'+rid,'assistant')})
            before=chat.state.list_conversations();temp=chat.turn(TA,integral_query=i.parse(TA),thread_id='__temp__',request_id=uid(),generation=0);self.assertIn('(1/18)x^9 − (1/4)x^2 + C',temp[-1]['content']);self.assertEqual(chat.state.list_conversations(),before)
            actual=i.solve;active=True
            def retire(q):
                nonlocal active
                answer=actual(q);active=False;return answer
            with patch.object(i,'solve',side_effect=retire),self.assertRaises(ReplyCancelled):chat.turn(EN,integral_query=q,thread_id=tid,request_id=uid(),generation=0,personal_current=lambda:active)
            self.assertEqual(chat.history(tid),result)
            def lock(q):
                answer=actual(q)
                with storage.connect(chat.database) as db:db.execute('UPDATE conversations SET locked=1 WHERE id=?',(tid,))
                return answer
            with patch.object(i,'solve',side_effect=lock),self.assertRaises(AssistantUnavailable):chat.turn(EN,integral_query=q,thread_id=tid,request_id=uid(),generation=0)
            self.assertEqual(chat.history(tid),result)
            manager=chat.delegated_tasks;rid=uid()
            with self.assertRaises(delegated_tasks.TaskError):manager.preview('Create a separate task: '+EN,'__draft__',uid(),0,OWNER,SESSION)
            review=manager.preview(COMMAND,'__draft__',rid,0,OWNER,SESSION);task=manager.create(message=COMMAND,source='__draft__',request_id=rid,generation=0,epoch=review['epoch'],revision=review['sourceRevision'],digest=review['digest'],expires=review['expires'],proof=review['proof'],owner=OWNER,session=SESSION,session_current=lambda:True)
            target=task['threadId'];before=chat.history(target)
            with patch.object(i,'solve',side_effect=AssertionError('Pending work must not execute')),self.assertRaises(AssistantUnavailable):chat.turn(EN,integral_query=q,thread_id=target,request_id=uid(),generation=0)
            self.assertEqual(chat.history(target),before);manager.control('cancel',task['id'],0,lambda:True)
            answer=chat.turn(EN,integral_query=q,thread_id=target,request_id=uid(),generation=0);self.assertIn(ANSWER,answer[-1]['content']);self.assertEqual(manager.status(target)['state'],'cancelled');adapter.reply.assert_not_called()

    def test_http_strict_owner_replay_and_all_five_namespaces(self):
        with TemporaryDirectory() as folder,patch('app.find_sources',side_effect=AssertionError('no web')):
            adapter=MockAdapter();adapter.reply=Mock(wraps=adapter.reply);server=ThreadingHTTPServer(('127.0.0.1',0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
            server.accounts=Accounts(Path(folder),lambda p:Chat(p,adapter));server.local_personal_keys=False;origin=f'http://127.0.0.1:{server.server_port}';Thread(target=server.serve_forever,daemon=True).start();path=t.INTEGRAL.endpoint
            try:
                with httpx.Client(base_url=origin,headers={'Origin':origin},trust_env=False) as a,httpx.Client(base_url=origin,headers={'Origin':origin},trust_env=False) as b:
                    payload={'message':EN,'threadId':'__draft__','requestId':uid(),'generation':0};self.assertEqual(a.post(path,json=payload).status_code,401)
                    def register(c,name):
                        r=c.post('/auth/register',json={'name':name,'email':name+'@example.test','password':'Synthetic-password-123456'});self.assertEqual(r.status_code,200,r.text);return json.loads(c.get('/account.js').text.removeprefix('window.account=').removesuffix(';'))['sessionContext']
                    ca,cb=register(a,'integral-a'),register(b,'integral-b');self.assertEqual(a.post(path,json=payload).status_code,403);a.headers['X-Oxygen-Workspace-Context']=ca;b.headers['X-Oxygen-Workspace-Context']=cb
                    for bad in ({**payload,'attachments':[]},{**payload,'tool':t.INTEGRAL.id},{**payload,'generation':False},{**payload,'message':'Integrate GitHub with ChatTPG'},{**payload,'threadId':'dot'},{**payload,'message':'Integrate '+'9'*181}):self.assertEqual(a.post(path,json=bad).status_code,400,bad)
                    self.assertEqual(a.post(path,content=json.dumps(payload)[:-1]+',"message":"Integrate 5x"}',headers={'Content-Type':'application/json'}).status_code,400)
                    self.assertEqual(a.post(path,json=payload,headers={'Origin':'https://other.invalid'}).status_code,403);self.assertEqual(a.post(path,json={**payload,'generation':99}).status_code,409)
                    r=a.post(path,json=payload);self.assertEqual(r.status_code,200,r.text);out=r.json();tid=out['threadId'];self.assertIn(ANSWER,out['messages'][-1]['content']);self.assertEqual(out['messages'][0]['requestId'],payload['requestId']);self.assertNotIn('integral:'+payload['requestId'],r.text)
                    with patch.object(i,'solve',side_effect=AssertionError('No replay work')):self.assertEqual(a.post(path,json=payload).json(),out)
                    for route,msg in (('/api/current-clock','Time in Dubai'),('/api/math-solve','Solve 2x+5=13'),('/api/math-derivative','Differentiate x^2'),('/api/chat','Explain basic calculus')):
                        self.assertEqual(a.post(route,json={**payload,'threadId':tid,'message':msg}).status_code,409)
                        first={**payload,'threadId':'__draft__','requestId':uid(),'message':msg};other=a.post(route,json=first);self.assertEqual(other.status_code,200,other.text);self.assertEqual(a.post(path,json={**first,'message':EN}).status_code,409)
                    self.assertEqual(b.post(path,json={**payload,'threadId':tid,'requestId':uid()}).status_code,409);self.assertEqual(b.post(path,json=payload,headers={'X-Oxygen-Workspace-Context':ca}).status_code,401)
                    self.assertEqual(a.post('/api/chat',json={**payload,'requestId':uid()}).status_code,409)
                    for unsupported in ('Integrate the attached polynomial','Integrate x^2 dx','Integrate x dy','Integrate from x=0 to x=1 x^2','Integrate πx^2','∫x^2 dx','Integrate xdx','Integrate x dθ','Integrate from a to b x^2','Integrate -x from 0 to 1','Integrate x over [0,1]','Integrate by u-substitution x^2'):
                        invalid={**payload,'requestId':uid(),'message':unsupported};review=a.post(path,json=invalid);self.assertEqual(review.status_code,200,review.text);self.assertIn('No answer was guessed',review.json()['messages'][-1]['content']);self.assertEqual(a.post('/api/chat',json={**invalid,'requestId':uid()}).status_code,409)
                    before=a.get('/api/conversations').json();temp=a.post(path,json={**payload,'threadId':'__temp__','requestId':uid(),'message':TA});self.assertTrue(temp.json()['temporary']);self.assertEqual(a.get('/api/conversations').json(),before)
                    clr={**payload,'requestId':uid(),'message':'Integrate 1/2x'};c=a.post(path,json=clr);self.assertEqual(c.status_code,200,c.text);self.assertIn('No answer was guessed',c.json()['messages'][-1]['content'])
                    with patch.object(i,'solve',side_effect=AssertionError('No replay work')):self.assertEqual(a.post(path,json=clr).json(),c.json())
                    edit={**clr,'threadId':c.json()['threadId'],'editMessageId':c.json()['messages'][0]['id'],'requestId':uid(),'message':'Explain calculus'};self.assertEqual(a.post('/api/chat',json=edit).status_code,200);self.assertEqual(a.post(path,json=clr).status_code,409)
                    self.assertEqual(a.post('/auth/logout',json={}).status_code,200);self.assertEqual(a.post(path,json=payload).status_code,401);self.assertEqual(adapter.reply.call_count,2)
            finally:server.shutdown();server.server_close()

    def test_concurrent_commit_integral_and_every_other_kind_both_directions(self):
        pairs=[p for kind in ('clock','algebra','derivative','provider') for p in (('integral',kind),(kind,'integral'))]
        for first,second in pairs:
            with self.subTest(first=first,second=second),TemporaryDirectory() as folder:
                db=Path(folder)/'chat.sqlite3';adapter=MockAdapter();chat1=Chat(db,adapter);chat2=Chat(db,adapter);rid=uid();started=Event();release=Event()
                actions={'integral':(i,'solve',EN,{'integral_query':i.parse(EN)}),'derivative':(d,'solve','Differentiate x^2',{'derivative_query':d.parse('Differentiate x^2')}),'algebra':(math_solver,'solve','Solve 2x+5=13',{'math_query':math_solver.parse('Solve 2x+5=13')}),'clock':(current_clock,'clock_answer','Time in Dubai',{'clock_query':current_clock.parse('Time in Dubai')}),'provider':(adapter,'reply','Explain basic calculus',{})}
                owner,attr,_,_=actions[first];real=getattr(owner,attr)
                def held(*args,**kwargs):started.set();self.assertTrue(release.wait(8));return real(*args,**kwargs)
                def run(chat,kind):
                    _,_,message,kw=actions[kind];return chat.turn(message,thread_id='__draft__',request_id=rid,generation=0,**kw)
                with patch.object(owner,attr,side_effect=held),ThreadPoolExecutor(2) as pool:
                    blocked=pool.submit(run,chat1,first)
                    try:self.assertTrue(started.wait(5));winner=run(chat2,second)
                    finally:release.set()
                    with self.assertRaisesRegex(AssistantUnavailable,'reply kind'):blocked.result(10)
                self.assertEqual(winner[0]['requestId'],rid);keys=t.receipt_keys(rid)
                with storage.connect(db) as conn:rows=conn.execute('SELECT client_turn,role FROM messages WHERE client_turn IN ('+','.join('?' for _ in keys)+')',keys).fetchall()
                key=keys[{'provider':0,'clock':1,'algebra':2,'derivative':3,'integral':4}[second]];self.assertEqual(set(rows),{(key,'user'),(key,'assistant')})


def verify_installed_sympy_oracle():
    """Local installed SymPy 1.14.0 only; never parse a raw user string."""
    import sympy as sp
    assert sp.__version__=='1.14.0',sp.__version__;x=sp.Symbol('x');rng=random.Random(20270103)
    for j in range(512):
        items=[(Fraction(rng.randrange(-30,31),rng.randrange(1,11)),rng.randrange(9)) for _ in range(rng.randrange(1,9))]
        raw=''.join((('-' if c<0 else '') if idx==0 else (' - ' if c<0 else ' + '))+literal(c,k,idx+j) for idx,(c,k) in enumerate(items));q=i.parse(('தொகையிடு: ' if j%2 else 'Integrate ')+raw);assert q is not None
        _,_,p,result=i.antiderivative(q.expression);trusted={}
        for c,k in items:trusted[(k,)]=trusted.get((k,),sp.Rational(0))+sp.Rational(c.numerator,c.denominator)
        original=sp.Poly.from_dict(trusted,x,domain='QQ');anti=original.integrate();diff=anti.diff()
        coefficients=lambda poly,n:tuple(Fraction(int(poly.nth(k).p),int(poly.nth(k).q)) for k in range(n))
        assert coefficients(original,9)==p and coefficients(anti,10)==result and diff==original and result[0]==0,raw
    print('PASS installed SymPy 1.14.0 trusted coefficient dictionaries: 512 independent integral/differentiation vectors; no raw expression evaluation or runtime dependency.')
