"""Run next to the FunFernus bot.py. Uses its configured Minecraft server only."""
import socket
import sys
import bot

def check():
    stage = 'CONFIG'
    try:
        cfg = bot.load_env()
        host, port = cfg['rcon_host'], cfg['rcon_port']
        if not host or host != host.strip() or '/' in host or '@' in host or host.count(':') == 1:
            return 'CONFIG_HOST: укажи только адрес, порт задай в RCON_PORT'
        if host.lower() in ('localhost','127.0.0.1','::1','0.0.0.0'):
            print('LOCAL_HOST: адрес указывает на сам контейнер бота')
        print('CONFIG OK, порт',port)
        stage = 'TCP'
        with socket.create_connection((host,port),timeout=6) as conn:
            print('TCP OK')
            conn.settimeout(8)
            stage = 'AUTH'
            bot.packet(conn,31,3,cfg['rcon_password'])
            print('AUTH OK')
            stage = 'LIST'
            reply = bot.packet(conn,32,2,'list')
            if not reply.strip():
                return 'LIST_EMPTY'
            return 'RCON OK'
    except socket.gaierror:
        return 'DNS_ERROR'
    except ConnectionRefusedError:
        return stage+'_REFUSED'
    except TimeoutError:
        return stage+'_TIMEOUT'
    except ConnectionResetError:
        return stage+'_RESET'
    except bot.Failure as exc:
        return stage+' '+(str(exc) if str(exc).startswith('RCON_') else 'CHECK_ENV')
    except OSError as exc:
        return stage+'_ERROR errno='+str(exc.errno)
    except Exception as exc:
        return stage+' '+type(exc).__name__

if __name__ == '__main__':
    result=check()
    print(result)
    sys.exit(0 if result=='RCON OK' else 1)
