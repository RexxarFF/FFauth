"""FunFernus • Discord REST worker + NobleWhitelist. Python 3.10+."""
import hashlib, hmac, json, re, secrets, socket, struct, sys, time
from pathlib import Path
from urllib import request, error, parse

class Failure(Exception):
    pass

class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None

def exact(conn,n):
    out=b''
    while len(out)<n:
        chunk=conn.recv(n-len(out))
        if not chunk: raise Failure('RCON_EOF')
        out+=chunk
    return out

def packet(conn,seq,kind,body):
    data=struct.pack('<ii',seq,kind)+body.encode()+bytes(2)
    conn.sendall(struct.pack('<i',len(data))+data)
    size=struct.unpack('<i',exact(conn,4))[0]
    if not 10<=size<=65536: raise Failure('RCON_SIZE')
    value=exact(conn,size)
    rid,typ=struct.unpack('<ii',value[:8])
    if rid==-1: raise Failure('RCON_PASSWORD')
    if rid!=seq or typ!=(2 if kind==3 else 0) or value[-2:]!=bytes(2):
        raise Failure('RCON_PROTOCOL')
    return value[8:-2].decode(errors='replace')

def add(cfg,name):
    if not re.fullmatch('[A-Za-z0-9_]{3,16}',name): raise Failure('INVALID_NAME')
    if not cfg.get('rcon_password'): raise Failure('RCON_NOT_CONFIGURED')
    try:
        with socket.create_connection((cfg['rcon_host'],int(cfg['rcon_port'])),6) as conn:
            conn.settimeout(8)
            packet(conn,31,3,cfg['rcon_password'])
            response=packet(conn,32,2,'nwl add name '+name)
    except OSError: raise Failure('RCON_CONNECTION') from None
    return confirm_nwl(cfg,name,response)

def confirm_nwl(cfg,name,response):
    line=' '.join(re.sub('§.', '',response).split()).casefold()
    if line == f'nwhitelist > player {name.casefold()} is already present in the whitelist.':
        if cfg:print('[FF 1.3.7] NWL_ALREADY_OK', name, flush=True)
        return {'listed':True,'name':name}
    if re.fullmatch(r'nwhitelist\s*>\s*player '+re.escape(name.casefold())+r' is already present in the whitelist[.!]?',line):
        return {'listed':True,'name':name}
    known=any(t and t.strip().casefold().replace('{nickname}',name.lower())==line for t in cfg.get('success_text',[]))
    ok=re.search(r'\b(successfully added|added to (?:the )?whitelist|already (?:in|on) (?:the )?whitelist|already whitelisted|успешно добавлен|добавлен в (?:белый список|вайтлист)|уже (?:в|находится в) (?:белом списке|вайтлисте))\b',line)
    negative=re.search(r'\b(not|never|failed|cannot|error|не|ошибка|невозможно|denied|unable)\b',line)
    if not known and (not ok or negative or not re.search(r'(?<!\w)'+re.escape(name.lower())+r'(?!\w)',line)):
        print('[FF 1.3.7] NobleWhitelist expected',repr(name),'got',repr(line[:240]),flush=True)
        raise Failure('NWL_UNCONFIRMED')
    return {'listed':True,'name':name}

def snow(value):
    if not re.fullmatch('[0-9]{15,22}',str(value)): raise Failure('DISCORD_ID')
    return str(value)

class Bot:
    def __init__(self,cfg):
        self.c=cfg
        self.site=cfg['site'].rstrip('/')
        if not re.fullmatch(r'https://[A-Za-z0-9.-]+',self.site) or len(cfg['bridge_secret'])<32 or not cfg['bot_token']:
            raise Failure('CONFIG')
        self.http=request.build_opener(NoRedirect)
    def call(self,path,data=None,method='POST',bridge=False):
        body=json.dumps(data,ensure_ascii=False,separators=(',',':')).encode() if data is not None else None
        headers={'Content-Type':'application/json','User-Agent':'DiscordBot ('+self.site+', 1.2)'}
        if bridge:
            ts=str(int(time.time()))
            nonce=secrets.token_hex(32)
            msg='\n'.join(['POST',path,ts,nonce,hashlib.sha256(body).hexdigest()])
            headers.update({'X-FF-Timestamp':ts,'X-FF-Nonce':nonce,'X-FF-Signature':hmac.new(self.c['bridge_secret'].encode(),msg.encode(),'sha256').hexdigest()})
        else: headers['Authorization']='Bot '+self.c['bot_token']
        url=(self.site if bridge else 'https://discord.com/api/v10')+path
        req=request.Request(url,data=body,headers=headers,method=method)
        try:
            with self.http.open(req,timeout=18) as res:
                raw=res.read(1000000)
                return json.loads(raw) if raw else {}
        except error.HTTPError as ex:
            if ex.code==429:
                try: time.sleep(min(120,max(1,float(ex.headers.get('Retry-After','5')))))
                except ValueError: time.sleep(5)
            raise Failure(('SITE_' if bridge else 'DISCORD_')+str(ex.code)) from None
        except (OSError,ValueError) as exc:
            cause=getattr(exc,'reason',exc)
            tag='INVALID_JSON' if isinstance(exc,ValueError) else 'TIMEOUT' if isinstance(cause,TimeoutError) else 'DNS' if isinstance(cause,socket.gaierror) else 'CONNECTION'
            raise Failure(('SITE_' if bridge else 'DISCORD_')+tag) from None
    def api(self,action,**kw):
        r=self.call('/api/discord-bridge.php',dict(action=action,**kw),bridge=True)
        if not r.get('ok'): raise Failure('SITE_RESPONSE')
        return r
    def message(self,channel,title,description,button='Открыть анкету',path='/admission',key='',color=0x9FE293):
        card={'title':title,'description':description,'color':color,'author':{'name':'FunFernus   •   Сезон 3','icon_url':self.site+'/assets/header-logo.png'},'footer':{'text':'FunFernus  /  Сообщество'}}
        if key=='panel': card['image']={'url':self.site+'/assets/banners/join-banner.jpg'}
        payload={'embeds':[card],'allowed_mentions':{'parse':[]},'components':[{'type':1,'components':[{'type':2,'style':5,'label':button,'url':self.site+path}]}]}
        if key:payload.update(nonce=hashlib.sha256(key.encode()).hexdigest()[:24],enforce_nonce=True)
        self.call('/channels/'+snow(channel)+'/messages',payload)
    def role(self,member,player):
        s=self.settings
        role=snow(s['player_role_id' if player else 'candidate_role_id'])
        if s['player_role_id']==s['candidate_role_id']: raise Failure('ROLE_CONFLICT')
        self.call(member+'/roles/'+role,None,'PUT')
        if player:self.call(member+'/roles/'+snow(s['candidate_role_id']),None,'DELETE')
    def job(self,j):
        c=j['candidate'];s=self.settings;k=j['kind'];did=snow(c['discord_id'])
        member='/guilds/'+snow(s['guild_id'])+'/members/'+did
        name=c.get('minecraft_name') or ''
        if k=='member.ensure':
            if j.get('join_access_token'):self.call(member,{'access_token':j['join_access_token']},'PUT')
            self.call(member,None,'GET')
            self.role(member,bool(c.get('user_id')))
            return {'joined':True,'role_assigned':True}
        if k=='account.provision':
            if c['status']!='approved' or int(j['payload']['revision'])!=int(c['revision']):raise Failure('STALE')
            return add(self.c,name)
        if k=='application.submitted':
            self.message(s['review_channel_id'],'Новая анкета  ·  #'+str(c['id']),'**'+name+'** хочет присоединиться. Ответы видны только в админке.','Рассмотреть','/admin/discord',j['event_key'],0xAFA5FF)
            return {}
        if k=='application.decision':
            decision=j['payload']['decision']
            if int(j['payload']['revision'])!=int(c['revision']):return {}
            if decision=='approved':return {}
            title='Уточните ответы' if decision=='revision' else 'Анкета отклонена'
            msg='На сайте есть комментарий команды. Вы можете обновить анкету.'
        elif k=='access.ready':
            if c.get('user_id'):return {}
            title='Проход открыт  ·  '+name
            msg='Войдите на сервер через AuthMe. Вернитесь на сайт, получите код и подтвердите ник в игре. Не вводите коды, присланные другими людьми.'
        elif k=='account.activated':
            self.role(member,True)
            title='Добро пожаловать, '+name+'!'
            msg='Профиль активирован. В игре используйте /bank, /shop и /business.'
        else:raise Failure('UNKNOWN_JOB')
        try:
            dm=self.call('/users/@me/channels',{'recipient_id':did})
            self.message(dm['id'],title,msg,'Мой профиль' if c.get('user_id') else 'Моя анкета','/profile' if c.get('user_id') else '/admission',j['event_key'])
        except Failure as ex:
            if str(ex)!='DISCORD_403':raise
            print('Личные сообщения закрыты, статус доступен на сайте',flush=True)
        return {}
    def tick(self):
        for j in self.api('poll')['jobs']:
            try:result=self.job(j)
            except Exception as ex:
                reason=str(ex) if isinstance(ex,Failure) else type(ex).__name__
                print(j['id'],j['kind'],reason,flush=True)
                self.api('ack',job_id=j['id'],lease_token=j['lease_token'],success=False,reason=reason)
            else:
                self.api('ack',job_id=j['id'],lease_token=j['lease_token'],success=True,result=result)
                print(j['id'],j['kind'],'OK',flush=True)
            return True
        return False

import os

def load_env(path=None):
    path=path or Path(__file__).resolve().with_name('.env')
    values={}
    if path.is_file():
        for n,line in enumerate(path.read_text(encoding='utf-8-sig').splitlines(),1):
            line=line.strip()
            if not line or line.startswith('#'):continue
            key,sep,val=line.removeprefix('export ').partition('=')
            key=key.strip()
            if not sep or not re.fullmatch('[A-Za-z_][A-Za-z_0-9]*',key):
                raise Failure(f'.env: проверь строку {n}')
            val=val.strip()
            if val.startswith(("'",'"')):
                if len(val)<2 or val[-1]!=val[0]:raise Failure(f'.env: кавычки в строке {n}')
                if val[0]=='"':
                    try:val=json.loads(val)
                    except ValueError:raise Failure(f'.env: экранирование в строке {n}') from None
                else:val=val[1:-1]
            values[key]=val
    def get(key,default=''):
        return os.environ.get(key,values.get(key,default))
    def number(key,default,lo,hi):
        try:v=int(get(key,default))
        except ValueError:raise Failure('Проверь '+key) from None
        if not lo<=v<=hi:raise Failure('Проверь '+key)
        return v
    for k in ('BRIDGE_SECRET','BOT_TOKEN','RCON_PASSWORD'):
        if not get(k).strip():raise Failure('Заполни '+k+' в .env или в панели хостинга')
    if len(get('BRIDGE_SECRET'))<32:raise Failure('BRIDGE_SECRET короче 32 символов')
    try:success=json.loads(get('SUCCESS_TEXT','[]'))
    except ValueError:raise Failure('Проверь SUCCESS_TEXT') from None
    if not isinstance(success,list) or not all(isinstance(t,str) and t.strip() for t in success):
        raise Failure('SUCCESS_TEXT должен быть массивом строк')
    return dict(oauth=get('DISCORD_CLIENT_SECRET',''),site=get('SITE','https://funfernus.ru'),bridge_secret=get('BRIDGE_SECRET'),
                bot_token=get('BOT_TOKEN'),panel_channel_id=get('PANEL_CHANNEL_ID'),
                rcon_host=get('RCON_HOST','127.0.0.1'),rcon_port=number('RCON_PORT','25575',1,65535),
                rcon_password=get('RCON_PASSWORD'),success_text=success,
                poll_seconds=number('POLL_SECONDS','5',3,3600))


import threading
from urllib.parse import urlencode

def relay(bot):
    cfg=bot.c.copy()
    if len(cfg['oauth'])<16:raise Failure('DISCORD_CLIENT_SECRET')
    cfg['bridge_secret']=hmac.new(cfg['bridge_secret'].encode(),('FF OAuth 133\n'+cfg['oauth']).encode(),'sha256').hexdigest()
    return Bot(cfg)

def post(b,action,**kw):
    return b.call('/api/discord-relay.php',dict(action=action,**kw),bridge=True)

def exchange(b,j):
    phase='TOKEN'
    try:
        if j['redirect_uri']!=b.site+'/api/discord.php?action=callback':return {'error':'oauth_state'}
        headers={'User-Agent':'DiscordBot ('+b.site+', 1.3.3)'}
        form=urlencode(dict(client_id=j['client_id'],client_secret=b.c['oauth'],grant_type='authorization_code',code=j['code'],redirect_uri=j['redirect_uri'])).encode()
        with b.http.open(request.Request('https://discord.com/api/oauth2/token',form,headers),timeout=14) as res:
            tokens=json.load(res)
        phase='PROFILE'
        headers['Authorization']='Bearer '+tokens['access_token']
        with b.http.open(request.Request('https://discord.com/api/v10/users/@me',headers=headers),timeout=14) as res:
            profile=json.load(res)
        snow(profile['id'])
        return dict(tokens={k:tokens[k] for k in ('access_token','refresh_token','scope','expires_in','token_type') if k in tokens},identity={k:profile.get(k) for k in ('id','username','global_name','avatar','bot')})
    except error.HTTPError as ex:return {'error':phase+'_'+str(ex.code)}
    except Exception:return {'error':phase+'_NET'}

def worker(b):
    while True:
        try:
            j=post(b,'poll')['job']
            if not j:
                time.sleep(3)
                continue
            result=exchange(b,j)
            if 'error' in result:print('OAuth:',result['error'],flush=True)
            if not post(b,'finish',id=j['id'],ticket=j['ticket'],result=result)['ok']:print('OAuth expired',flush=True)
            del j,result
        except Exception as ex:
            print('OAuth:',str(ex) if isinstance(ex,Failure) else 'NETWORK',flush=True)
            time.sleep(10)

def main():
    print('[FF 1.3.7]',Path(__file__).resolve(),flush=True)
    sample='nwhitelist > player r3xxar is already present in the whitelist.'
    if confirm_nwl({},'R3xxar',sample)!={'listed':True,'name':'R3xxar'}:
        raise Failure('NWL_SELFTEST_FAILED')
    print('[FF 1.3.7] NWL_SELFTEST_OK (offline)',flush=True)
    if '--check-nwl' in sys.argv:return
    if '--keys' in sys.argv:
        print('token_key:',secrets.token_hex(32),'\nbridge_secret:',secrets.token_hex(32));return
    bot=Bot(load_env())
    if '--check-env' in sys.argv:
        print('Настройки загружены. Подключения не проверялись.');return
    if '--panel' in sys.argv:
        bot.message(bot.c['panel_channel_id'],'Твой путь в FunFernus','**01**   Войди через Discord.\n**02**   Расскажи о себе в анкете.\n**03**   После одобрения подтверди ник в Minecraft.','Войти в FunFernus',key='panel');return
    if '--check-oauth' in sys.argv:
        b=relay(bot)
        if not post(b,'check').get('ok'):raise Failure('SITE')
        print('SITE OK')
        try:
            with b.http.open(request.Request('https://discord.com/api/oauth2/token',b'grant_type=authorization_code',{'User-Agent':'DiscordBot ('+b.site+', 1.3.3)'}),timeout=12):raise Failure('Unexpected response')
        except error.HTTPError as ex:
            if ex.code not in (400,401):raise Failure('DISCORD_'+str(ex.code))
        except OSError:raise Failure('DISCORD_NETWORK')
        bot.call('/users/@me',None,'GET')
        print('DISCORD OK')
        return
    if '--check' not in sys.argv and bot.c['oauth']:
        threading.Thread(target=worker,args=(relay(bot),),daemon=True).start()
    refresh=0
    while True:
        try:
            if time.monotonic()>=refresh:
                bot.settings=bot.api('settings')['settings']
                for field in ('guild_id','candidate_role_id','player_role_id','review_channel_id'):snow(bot.settings[field])
                bot.call('/guilds/'+bot.settings['guild_id'],None,'GET')
                if '--check' in sys.argv:print('Сайт и Discord доступны. RCON не проверялся.');return
                refresh=time.monotonic()+60
            if not bot.tick():time.sleep(max(3,int(bot.c.get('poll_seconds',5))))
        except Exception as ex:
            print(str(ex) if isinstance(ex,Failure) else type(ex).__name__,flush=True)
            if '--check' in sys.argv:sys.exit(1)
            time.sleep(15)
if __name__=='__main__':
    try:main()
    except Failure as e:sys.exit(str(e))
    except (OSError,UnicodeError):sys.exit('Не удалось прочитать .env. Проверь доступ и UTF-8.')
