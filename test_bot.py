import bot, socket, struct, threading, unittest
from unittest.mock import Mock

class Tests(unittest.TestCase):
    def rcon(self,reply):
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',0))
            sock.listen()
            requests=[]
            def run():
                with sock.accept()[0] as c:
                    for text in ['',reply]:
                        raw=bot.exact(c,struct.unpack('<i',bot.exact(c,4))[0])
                        seq,kind=struct.unpack('<ii',raw[:8])
                        requests.append((kind,raw[8:-2].decode()))
                        data=struct.pack('<ii',seq,2 if kind==3 else 0)+text.encode()+bytes(2)
                        c.sendall(struct.pack('<i',len(data))+data)
            th=threading.Thread(target=run,daemon=True);th.start()
            try:return bot.add(dict(rcon_host='127.0.0.1',rcon_port=sock.getsockname()[1],rcon_password='test'),'Demo_Fern')
            finally:
                th.join(3)
                self.assertEqual(requests,[(3,'test'),(2,'nwl add name Demo_Fern')])
    def test_confirm(self):self.assertTrue(self.rcon('Demo_Fern добавлен в белый список')['listed'])
    def test_duplicate(self):self.assertTrue(self.rcon('Demo_Fern already whitelisted')['listed'])
    def test_denied(self):
        for msg in ['','Unknown command','Demo_Fern not added to the whitelist']:
            with self.assertRaises(bot.Failure): self.rcon(msg)
    def test_name(self):
        with self.assertRaises(bot.Failure):bot.add({},'bad name')
    def test_roles(self):
        b=bot.Bot(dict(site='https://funfernus.ru',bridge_secret='x'*64,bot_token='dummy'))
        b.settings=dict(guild_id='1'*18,candidate_role_id='2'*18,player_role_id='3'*18)
        b.call=Mock(return_value={})
        job=dict(candidate=dict(discord_id='4'*18),kind='member.ensure',join_access_token='sample')
        self.assertTrue(b.job(job)['role_assigned'])
        self.assertTrue(b.call.call_args.args[0].endswith('2'*18))
        self.assertEqual(b.call.call_args.args[-1],'PUT')
if __name__=='__main__':unittest.main()
