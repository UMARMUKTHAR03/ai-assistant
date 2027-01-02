"""Exact bounded polynomial engine and authenticated distinct receipt tests."""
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
from backend import polynomial_derivative as d,tool_registry as t,current_clock,math_solver,storage,delegated_tasks,intent_planner
from backend.accounts import Accounts
from backend.assistant_state import AssistantUnavailable
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from tests.browser_workspace_entry import Quiet

EN='Differentiate 3x^4 - 2x^2 + 5x - 7'
TA='வகையிடு: (1/2)x^8 - x/2'
ANSWER='12x^3 − 4x + 5'

def uid():return str(uuid4())

def literal(coeff,power,style):
    mag=abs(coeff);suffix='x' if power==1 else f'x^{power}' if power else ''
    if mag.denominator==1:
        if suffix:return ('' if mag==1 else str(mag.numerator)+(' * ' if style%2 else ''))+suffix
        return str(mag.numerator)
    fraction=f'{mag.numerator}/{mag.denominator}'
    if not suffix:return fraction
    if mag.numerator==1 and style%3==0:return suffix+'/'+str(mag.denominator)
    return ('('+fraction+')' if style%2 else fraction+' * ')+suffix

class PolynomialTests(TestCase):
    def test_known_exact_and_per_term_steps(self):
        self.assertIn('**Derivative:** `'+ANSWER+'`',d.solve(d.parse(EN)))
        self.assertIn('**வகைக்கெழு:** `4x^7 − 1/2`',d.solve(d.parse(TA)))
        for msg,expected in [('Differentiate x','1'),('Differentiate 12/7','0'),('Differentiate x^0','0'),('Differentiate x^8 - x^8 + x - x','0'),('Differentiate 0x⁸ + 2x⁴','8x^3'),('Differentiate .25x^3 - 1.5x','(3/4)x^2 − 3/2'),('Differentiate 1/3*x^2 + (2/3)x**2','2x'),('Differentiate 2 x with respect to x step by step','2'),('DIFFERENTIATE x^2 With Respect To x Step By Step','2x'),('Differentiate −x³ + 4×x − 7','−3x^2 + 4'),('Differentiate x² ÷ 2','x'),('Differentiate -x^0','0')]:
            with self.subTest(msg=msg):self.assertIn('**Derivative:** `'+expected+'`',d.solve(d.parse(msg)))
        out=d.solve(d.parse('Differentiate x^0 + x^3 - x^3 + 5'))
        self.assertIn('d(x^0)/dx',out);self.assertIn('d(x^3)/dx',out);self.assertIn('d(−x^3)/dx',out);self.assertIn('D[k] = (k+1)·P[k+1]',out)

    def test_400_seeded_exact_source_coefficient_identities(self):
        rng=random.Random(74819)
        for j in range(400):
            items=[(Fraction(rng.randrange(-12,13),rng.randrange(1,8)),rng.randrange(9)) for _ in range(rng.randrange(1,9))]
            raw=''.join((('-' if c<0 else '') if i==0 else (' - ' if c<0 else ' + '))+literal(c,k,i+j) for i,(c,k) in enumerate(items))
            msg=('வகையிடு: ' if j%2 else 'Differentiate ')+raw;self.assertLessEqual(len(msg),d.MAX_QUERY)
            q=d.parse(msg);self.assertIsNotNone(q,msg);source,steps,p,result=d.derivative(q.expression)
            expected=tuple(sum((c for c,n in items if n==k),Fraction(0)) for k in range(9));expected_d=tuple(sum((c*n for c,n in items if n==k+1),Fraction(0)) for k in range(9))
            self.assertEqual([(x.coefficient,x.degree) for x in source],items,msg);self.assertEqual(p,expected,msg);self.assertEqual(result,expected_d,msg)
            self.assertEqual([x.coefficient for x in steps],[n*c for c,n in items]);self.assertLessEqual(len(d.solve(q).encode()),8192)

    def test_malformed_bounds_and_ordinary_nonclaims_js_parity(self):
        malformed=['Differentiate '+x for x in ('1/2x','x^-1','x⁻¹','x⁹','θ^2','2 θ^2','πx^2','θ x^2','½x^2','x′','∂x/∂t','K^2','ſ^3','sin θ','cos θ','2 sin θ','√x','x^1.5','x^9','x^12','x^00','x^(1/2)','sin(x)','sin x','sqrt(x)','2 sin(x)','x(x+1)','(x+1)^2','2x/3','x/y','x*y','x^2 + y','X^2','x^2=4','x^2 at x=1','x^2 with respect to y','x^2 and upload','x^2; execute()','0/0','(1/0)x','x++x','x--x','x+','https://example.invalid','this equation','this file','the attached PDF','attached image','the attached polynomial','the attached polynomial from the file','this attached equation','the selected expression','the selected file','this attachment','derivative of x^2','with respect to x','x from first principles','x^2 from first principles','1234567890123x','0.123456789012x',' + '.join(['x']*17))]
        malformed+=['வகையிடு: sin(x)','Differentiate']
        ordinary=['Differentiate between Python and Java','Differentiate a function from a method','Differentiate function vs method','Differentiate the function from the method','Differentiate function from method','Differentiate the attached image from the reference photo','Differentiate 2 vehicles','Differentiate Kelvin and Celsius','Differentiate ſymbols and notation','What is the derivative of x^2?','How do I differentiate x^2?','Explain the power rule','Do not differentiate x^2','Differentiate these images','حل مشتقة x^2','x^3','Solve 2x+5=13','Time in Dubai']
        valid=[EN,TA,'Differentiate 2 x with respect to x step by step','Differentiate\u00a0x^3','Differentiate x**8','Differentiate x⁰']
        invalid_bounds=['Differentiate x^2\n then explain','Differentiate '+('9'*170),'Differentiate x\u200b^2','Differentiate\u200bx^2']
        for m in malformed:
            with self.subTest(m=m):
                self.assertTrue(d.matches(m));q=d.parse(m);self.assertIsNotNone(q,m);self.assertIn('விடையை ஊகிக்கவில்லை' if q.tamil else 'No answer was guessed',d.solve(q),m)
        for m in ordinary:self.assertFalse(d.matches(m),m);self.assertIsNone(d.parse(m),m)
        for m in invalid_bounds:self.assertTrue(d.matches(m),m);self.assertIsNone(d.parse(m),m)
        self.assertEqual(d.derivative('999999999999x^8')[3][7],8*999999999999)
        for expr in (' + '.join('x/'+n for n in ['999999999989','999999999937','999999999929','999999999893','999999999883']),):
            with self.assertRaises(d.Unsupported):d.derivative(expr)
        for n,den in ((1<<128,1),(1,1<<128),(1<<256,1)):
            with self.assertRaises(d.Unsupported):d._fraction(n,den)
        with self.assertRaises(d.Unsupported):d._add(Fraction((1<<128)-1,(1<<128)-3),Fraction((1<<128)-5,(1<<128)-7))
        xs=valid+malformed+invalid_bounds+ordinary
        script='global.window=global;'+Path('web/js/math-derivative.js').read_text()+'console.log(JSON.stringify('+json.dumps(xs,ensure_ascii=False)+'.map(x=>[localDerivativeIntent(x),localDerivativeBounded(x)])))'
        actual=json.loads(subprocess.check_output(['node','-e',script],text=True))
        self.assertEqual([row[0] for row in actual],[d.matches(x) for x in xs]);self.assertTrue(all(row[1] for row in actual[:len(valid)+len(malformed)]));self.assertTrue(all(not row[1] for row in actual[len(valid)+len(malformed):len(valid)+len(malformed)+len(invalid_bounds)]))

    def test_broker_scope_cancellation_and_no_planner_delegation(self):
        request=t.prepare(t.DERIVATIVE,EN);scope=t.TurnScope('__draft__',uid(),'General')
        out=t.execute(request,scope,current=lambda:True);self.assertIn(ANSWER,out.answer);self.assertEqual(out.sources,())
        for kw in ('has_project_id','has_files','has_personal_provider','has_shared_provider','has_voice','has_visual','plan','study','edit','reuse','context_consent','personalized','has_temporary_context'):
            with self.assertRaises(t.ToolRejected):t.authorize(request,replace(scope,**{kw:True}))
        with self.assertRaises(t.ToolRejected):t.authorize(replace(request,arguments=d.Query(False,'5x')),scope)
        with self.assertRaises(t.ToolRejected):t.bind_legacy(EN,derivative_query=d.Query(False,'5x'))
        with self.assertRaises(t.ToolRejected):t.bind_legacy(EN,clock_query=(False,('dubai',)),derivative_query=request.arguments)
        with patch.object(d,'solve',side_effect=AssertionError('stale work must not run')),self.assertRaises(t.ToolCancelled):t.execute(request,scope,current=lambda:False)
        states=iter((True,False))
        with self.assertRaises(t.ToolCancelled):t.execute(request,scope,current=lambda:next(states))
        with patch.object(d,'solve',return_value='த'*3000),self.assertRaises(t.ToolRejected):t.execute(request,scope,current=lambda:True)
        self.assertIs(delegated_tasks.CAPABILITY,t.ALGEBRA)
        self.assertEqual([c['id'] for c in intent_planner.capability_projection()['capabilities']],['local.current_clock','local.exact_algebra'])

    def test_real_chat_receipt_cancel_lock_and_direct_protection(self):
        with TemporaryDirectory() as folder,patch('app.find_sources',side_effect=AssertionError('no web')):
            adapter=MockAdapter();adapter.reply=Mock(side_effect=AssertionError('no model'))
            chat=Chat(Path(folder)/'local.sqlite3',adapter);resolved={};q=d.parse(EN);rid=uid()
            with self.assertRaises(AssistantUnavailable):chat.turn(EN,thread_id='__draft__',request_id=uid(),generation=0)
            result=chat.turn(EN,derivative_query=q,thread_id='__draft__',request_id=rid,generation=0,resolved_thread=resolved)
            tid=resolved['id'];self.assertEqual(result[0]['requestId'],rid);self.assertIn(ANSWER,result[-1]['content']);self.assertNotIn('sources',result[-1])
            with storage.connect(chat.database) as db:self.assertEqual(set(db.execute('SELECT client_turn,role FROM messages WHERE client_turn=?',('derivative:'+rid,)).fetchall()),{('derivative:'+rid,'assistant'),('derivative:'+rid,'user')})
            before=chat.state.list_conversations();temp=chat.turn(TA,derivative_query=d.parse(TA),thread_id='__temp__',request_id=uid(),generation=0);self.assertIn('4x^7 − 1/2',temp[-1]['content']);self.assertEqual(chat.state.list_conversations(),before)
            actual=d.solve;active=True
            def retire(q):
                nonlocal active
                answer=actual(q);active=False;return answer
            with patch.object(d,'solve',side_effect=retire),self.assertRaises(ReplyCancelled):chat.turn(EN,derivative_query=q,thread_id=tid,request_id=uid(),generation=0,personal_current=lambda:active)
            self.assertEqual(chat.history(tid),result)
            def lock(q):
                answer=actual(q)
                with storage.connect(chat.database) as db:db.execute('UPDATE conversations SET locked=1 WHERE id=?',(tid,))
                return answer
            with patch.object(d,'solve',side_effect=lock),self.assertRaises(AssistantUnavailable):chat.turn(EN,derivative_query=q,thread_id=tid,request_id=uid(),generation=0)
            self.assertEqual(chat.history(tid),result);adapter.reply.assert_not_called()

    def test_pending_task_and_separate_task_policy_unchanged(self):
        from tests.test_delegated_tasks import COMMAND,OWNER,SESSION
        with TemporaryDirectory() as folder:
            adapter=MockAdapter();adapter.reply=Mock(side_effect=AssertionError('No provider'))
            chat=Chat(Path(folder)/'task.sqlite3',adapter);manager=chat.delegated_tasks;rid=uid()
            with self.assertRaises(delegated_tasks.TaskError):manager.preview('Create a separate task: '+EN,'__draft__',uid(),0,OWNER,SESSION)
            review=manager.preview(COMMAND,'__draft__',rid,0,OWNER,SESSION)
            created=manager.create(message=COMMAND,source='__draft__',request_id=rid,generation=0,epoch=review['epoch'],revision=review['sourceRevision'],digest=review['digest'],expires=review['expires'],proof=review['proof'],owner=OWNER,session=SESSION,session_current=lambda:True)
            target=created['threadId'];before=chat.history(target)
            with patch.object(d,'solve',side_effect=AssertionError('Pending work must not run')),self.assertRaises(AssistantUnavailable):chat.turn(EN,derivative_query=d.parse(EN),thread_id=target,request_id=uid(),generation=0)
            self.assertEqual(chat.history(target),before);manager.control('cancel',created['id'],0,lambda:True)
            answer=chat.turn(EN,derivative_query=d.parse(EN),thread_id=target,request_id=uid(),generation=0)
            self.assertIn(ANSWER,answer[-1]['content']);self.assertEqual(manager.status(target)['state'],'cancelled');adapter.reply.assert_not_called()

    def test_http_scope_strict_body_cross_owner_and_all_four_namespaces(self):
        with TemporaryDirectory() as folder,patch('app.find_sources',side_effect=AssertionError('no web')):
            adapter=MockAdapter();adapter.reply=Mock(wraps=adapter.reply)
            server=ThreadingHTTPServer(('127.0.0.1',0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
            server.accounts=Accounts(Path(folder),lambda p:Chat(p,adapter));server.local_personal_keys=False
            origin=f'http://127.0.0.1:{server.server_port}';Thread(target=server.serve_forever,daemon=True).start();path=t.DERIVATIVE.endpoint
            try:
                with httpx.Client(base_url=origin,headers={'Origin':origin},trust_env=False) as a,httpx.Client(base_url=origin,headers={'Origin':origin},trust_env=False) as b:
                    payload={'message':EN,'threadId':'__draft__','requestId':uid(),'generation':0}
                    self.assertEqual(a.post(path,json=payload).status_code,401)
                    def register(c,name):
                        r=c.post('/auth/register',json={'name':name,'email':name+'@example.test','password':'Synthetic-password-123456'});self.assertEqual(r.status_code,200,r.text)
                        return json.loads(c.get('/account.js').text.removeprefix('window.account=').removesuffix(';'))['sessionContext']
                    ca,cb=register(a,'derivative-a'),register(b,'derivative-b');self.assertEqual(a.post(path,json=payload).status_code,403)
                    a.headers['X-Oxygen-Workspace-Context']=ca;b.headers['X-Oxygen-Workspace-Context']=cb
                    for bad in ({**payload,'attachments':[]},{**payload,'tool':t.DERIVATIVE.id},{**payload,'generation':False},{**payload,'message':'What is differentiation?'},{**payload,'threadId':'dot'},{**payload,'message':'Differentiate '+'9'*181}):self.assertEqual(a.post(path,json=bad).status_code,400,bad)
                    self.assertEqual(a.post(path,content=json.dumps(payload)[:-1]+',"message":"Differentiate 5x"}',headers={'Content-Type':'application/json'}).status_code,400)
                    self.assertEqual(a.post(path,json=payload,headers={'Origin':'https://other.invalid'}).status_code,403)
                    self.assertEqual(a.post(path,json={**payload,'generation':99}).status_code,409)
                    r=a.post(path,json=payload);self.assertEqual(r.status_code,200,r.text);out=r.json();tid=out['threadId'];self.assertIn(ANSWER,out['messages'][-1]['content']);self.assertEqual(out['messages'][0]['requestId'],payload['requestId']);self.assertNotIn('derivative:'+payload['requestId'],r.text)
                    with patch.object(d,'solve',side_effect=AssertionError('No replay work')):self.assertEqual(a.post(path,json=payload).json(),out)
                    for route,msg in (('/api/current-clock','Time in Dubai'),('/api/math-solve','Solve 2x+5=13'),('/api/chat','Explain basic calculus')):
                        self.assertEqual(a.post(route,json={**payload,'threadId':tid,'message':msg}).status_code,409)
                        first={**payload,'threadId':'__draft__','requestId':uid(),'message':msg};orig=a.post(route,json=first);self.assertEqual(orig.status_code,200,orig.text)
                        self.assertEqual(a.post(path,json={**first,'message':EN}).status_code,409)
                    self.assertEqual(b.post(path,json={**payload,'threadId':tid,'requestId':uid()}).status_code,409)
                    self.assertEqual(b.post(path,json=payload,headers={'X-Oxygen-Workspace-Context':ca}).status_code,401)
                    self.assertEqual(a.post('/api/chat',json={**payload,'requestId':uid()}).status_code,409)
                    for unsupported in ('Differentiate x⁹','Differentiate x⁻¹','Differentiate θ^2','Differentiate sin θ','Differentiate πx^2','Differentiate θ x^2','Differentiate ½x^2','Differentiate x′','Differentiate ∂x/∂t','Differentiate K^2','Differentiate ſ^3','Differentiate the attached polynomial','Differentiate this attachment','Differentiate x from first principles'):
                        invalid={**payload,'requestId':uid(),'message':unsupported};review=a.post(path,json=invalid);self.assertEqual(review.status_code,200,review.text);self.assertIn('No answer was guessed',review.json()['messages'][-1]['content']);self.assertEqual(a.post('/api/chat',json={**invalid,'requestId':uid()}).status_code,409)
                    before=a.get('/api/conversations').json();temp=a.post(path,json={**payload,'threadId':'__temp__','requestId':uid(),'message':TA});self.assertTrue(temp.json()['temporary']);self.assertEqual(a.get('/api/conversations').json(),before)
                    clr={**payload,'requestId':uid(),'message':'Differentiate 1/2x'};c=a.post(path,json=clr);self.assertEqual(c.status_code,200,c.text);self.assertIn('No answer was guessed',c.json()['messages'][-1]['content'])
                    with patch.object(d,'solve',side_effect=AssertionError('No replay work')):self.assertEqual(a.post(path,json=clr).json(),c.json())
                    edit={**clr,'threadId':c.json()['threadId'],'editMessageId':c.json()['messages'][0]['id'],'requestId':uid(),'message':'Explain calculus'}
                    self.assertEqual(a.post('/api/chat',json=edit).status_code,200);self.assertEqual(a.post(path,json=clr).status_code,409)
                    self.assertEqual(a.post('/auth/logout',json={}).status_code,200);self.assertEqual(a.post(path,json=payload).status_code,401)
                    self.assertEqual(adapter.reply.call_count,2)
            finally:server.shutdown();server.server_close()

    def test_concurrent_cross_kind_commit_both_directions(self):
        for first,second in [('derivative','algebra'),('algebra','derivative'),('derivative','clock'),('clock','derivative'),('derivative','provider'),('provider','derivative')]:
            with self.subTest(first=first,second=second),TemporaryDirectory() as folder:
                db=Path(folder)/'chat.sqlite3';adapter=MockAdapter();chat1=Chat(db,adapter);chat2=Chat(db,adapter);rid=uid();started=Event();release=Event()
                actions={'derivative':(d,'solve',EN,{'derivative_query':d.parse(EN)}),'algebra':(math_solver,'solve','Solve 2x+5=13',{'math_query':math_solver.parse('Solve 2x+5=13')}),'clock':(current_clock,'clock_answer','Time in Dubai',{'clock_query':current_clock.parse('Time in Dubai')}),'provider':(adapter,'reply','Explain basic calculus',{})}
                owner,attr,_,_=actions[first];real=getattr(owner,attr)
                def held(*args,**kwargs):started.set();self.assertTrue(release.wait(8));return real(*args,**kwargs)
                def run(chat,kind):
                    _,_,msg,kw=actions[kind];return chat.turn(msg,thread_id='__draft__',request_id=rid,generation=0,**kw)
                with patch.object(owner,attr,side_effect=held),ThreadPoolExecutor(2) as pool:
                    blocked=pool.submit(run,chat1,first)
                    try:self.assertTrue(started.wait(5));winner=run(chat2,second)
                    finally:release.set()
                    with self.assertRaisesRegex(AssistantUnavailable,'reply kind'):blocked.result(10)
                self.assertEqual(winner[0]['requestId'],rid);keys=t.receipt_keys(rid)
                with storage.connect(db) as conn:rows=conn.execute('SELECT client_turn,role FROM messages WHERE client_turn IN ('+','.join('?' for _ in keys)+')',keys).fetchall()
                key=keys[{'provider':0,'clock':1,'algebra':2,'derivative':3}[second]];self.assertEqual(set(rows),{(key,'user'),(key,'assistant')})


def verify_installed_sympy_oracle():
    """Explicit local verification only; no CI/runtime dependency or raw parsing.

    Run with already-installed SymPy 1.14.0: trusted synthetic coefficient
    dictionaries only, never sympify a user expression. The dependency-free
    400-case test above always runs in ordinary CI.
    """
    import sympy as sp
    assert sp.__version__=='1.14.0',sp.__version__
    x=sp.Symbol('x');rng=random.Random(20270102)
    for j in range(512):
        items=[(Fraction(rng.randrange(-30,31),rng.randrange(1,11)),rng.randrange(9)) for _ in range(rng.randrange(1,9))]
        raw=''.join((('-' if c<0 else '') if i==0 else (' - ' if c<0 else ' + '))+literal(c,k,i+j) for i,(c,k) in enumerate(items))
        q=d.parse(('வகையிடு: ' if j%2 else 'Differentiate ')+raw);assert q is not None
        _,_,p,result=d.derivative(q.expression)
        trusted={}
        for c,k in items:trusted[(k,)]=trusted.get((k,),sp.Rational(0))+sp.Rational(c.numerator,c.denominator)
        original=sp.Poly.from_dict(trusted,x,domain='QQ');diff=original.diff()
        independent=lambda poly:tuple(Fraction(int(poly.nth(k).p),int(poly.nth(k).q)) for k in range(9))
        assert independent(original)==p and independent(diff)==result,raw
    print('PASS installed SymPy 1.14.0 trusted coefficient dictionaries: 512 independent derivative vectors; no raw expression evaluation or runtime dependency.')
