import asyncio
import logging
import dataclasses
import random

logging.basicConfig(level=logging.DEBUG)

IRC_SERVER_URI = "localhost"
IRC_SERVER_URI = "127.0.0.1"
IRC_SERVER_PORT = 6667
BOT_NAME = "botphrases"

CHANNELS = ["test"]

class Source:
    def __init__(self, data: str):
        self._raw = data

        user_mark = data.find("!")
        if user_mark < 0:
            self.nickname = data
            return

        host_mark = data.find("@", user_mark+1)
        self.nickname = data[:user_mark]

        if host_mark < 0:
            self.user = data[(user_mark+1):]
        else:
            self.user = data[(user_mark+1):host_mark]
            self.host = data[(host_mark+1):]



@dataclasses.dataclass
class Command:
    tags: str | None
    source: Source | None
    command: str
    params: str



def send_message(writer: asyncio.StreamWriter, message: str):
    logging.debug(f"sent {message}")
    payload = message + "\r\n"
    writer.write(payload.encode())


def parse_command(msg) -> Command:
    data = msg.split(" ")

    cmdidx = 0
    tags = None
    source = None

    for idx, el in enumerate(data):
        if el.startswith("@"):
            tags = el[1:]
            continue

        if el.startswith(":"):
            source = Source(el[1:])
            continue

        cmdidx = idx
        break



    return Command(tags, source, data[cmdidx],
                   " ".join(data[cmdidx+1:]))


def parse_reply(msg) -> tuple[int, str, str]:
    data = msg.split(" ")

    replyidx = 0
    for idx, d in enumerate(data):
        if (":" not in d) and d.isdigit():
            replyidx = idx
            break

    after = data[replyidx+1:]
    before = data[:replyidx]
    return (int(data[replyidx]), " ".join(after), " ".join(before))


async def send_initialization(
        writer: asyncio.StreamWriter,
        reader: asyncio.StreamReader
):
    send_message(writer, f"NICK {BOT_NAME}")
    send_message(writer, f"USER {BOT_NAME} 0 * :Arthurverse character phrases")
    await writer.drain()

    buffer = ""
    welcomed = False
    my_info = False
    support_set_received = False

    while True:
        if welcomed and my_info:
            return

        b = await reader.read(4096)
        buffer += b.decode(errors="ignore")

        *msgs, buffer = buffer.split("\r\n")
        for msg in msgs:
            logging.debug(f"init recv {msg}")
            numcode, data, _before = parse_reply(msg)

            match numcode:
                case 1: # RPL_WELCOME
                    welcomed = True
                case 4: # RPL_MYINFO
                    my_info = True
                case 5: # RPL_ISUPPORT
                    support_set_received = True


def parse_privmsg(data: str) -> (str, str):
    spaceidx = data.find(" :")
    channels = data[:spaceidx].split(",")
    msg = data[(spaceidx+2):]

    return (channels[0], msg)


async def awaited_task(writer: asyncio.StreamWriter, source_channel: str, tid: int):
    await asyncio.sleep(10)
    send_message(writer, f"PRIVMSG {source_channel} :tid {tid} answered after 10 seconds")

task_list = set()

async def check_command(writer: asyncio.StreamWriter, message: str, source_channel: str):    
    mdata = message.split(" ")
    if mdata[0] != ("!" + BOT_NAME):
        return
    
    match mdata[1].lower():
        case "echo":
            mout = " ".join(mdata[2:])
            send_message(writer, f"PRIVMSG {source_channel} :{mout}")
        case "hello":
            send_message(writer, f"PRIVMSG {source_channel} :Hello :)")
        case "help":
            send_message(writer,
                         f"PRIVMSG {source_channel} :commands available: echo, hello, help, await")
        case "await":
            tid = random.randint(1, 100000)
            task = asyncio.create_task(awaited_task(writer, source_channel, tid))            
            task_list.add(task)
            task.add_done_callback(task_list.discard)
            
            send_message(writer, f"PRIVMSG {source_channel} :we'll be back in 10s, you can type other commands (tid: {tid})")

    await writer.drain()




async def main_loop():
    reader, writer = await asyncio.open_connection(IRC_SERVER_URI, IRC_SERVER_PORT)
    print(f"connected to {IRC_SERVER_URI}:{IRC_SERVER_PORT}")

    await send_initialization(writer, reader)

    channel_list = ",".join(["#"+c for c in CHANNELS])
    send_message(writer, f"JOIN {channel_list}")
    await writer.drain()

    buffer = ""

    try:
        while True:
            b = await reader.read(4096)
            buffer += b.decode(errors="ignore")

            *msgs, buffer = buffer.split("\r\n")
            for msg in msgs:
                logging.debug(f"recv {msg}")
                cmd = parse_command(msg)

                match cmd.command:
                    case "PING":
                        send_message(writer, "PONG " + cmd.params)
                        await writer.drain()
                    case "PRIVMSG":
                        channel, message = parse_privmsg(cmd.params)
                        logging.info(f"msg from {cmd.source.nickname} to {channel}: {message}")

                        source_channel = channel if channel.startswith("#") else cmd.source.nickname
                        await check_command(writer, message, source_channel)
    except asyncio.CancelledError:
        print("C-c detected. Bye")

        send_message(writer, f"QUIT :interrupted by the user")
        await writer.drain()






def main() -> None:
    print("Hello from botphrases!")
    asyncio.run(main_loop())
