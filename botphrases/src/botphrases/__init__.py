import asyncio
import logging
import dataclasses
import random
import json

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



@dataclasses.dataclass
class Quote:
    text: str
    author: str
    source: str


def load_quotes() -> list[Quote]:
    QUOTE_PATH = "/home/arthurmco/repos/books-botset/quotes.json"

    with open(QUOTE_PATH, "r") as f:
        data = json.load(f)
        return [Quote(**q) for q in data]



def send_message(writer: asyncio.StreamWriter, message: str):
    logging.debug(f"sent {message}")
    payload = message + "\r\n"
    writer.write(payload.encode())

def send_privmsg(writer: asyncio.StreamWriter, to: str, message: str):
    send_message(writer, f"PRIVMSG {to} :{message}")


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

def parse_capabilities(message: str) -> dict[str, any]:
    mend = message.find(":are supported")
    data = message[:mend].split(" ")


    def _capabilities_kv(s):
        sparts = s.split("=")

        if len(sparts) > 1:
            val = sparts[1]
            if val.isdigit():
                val = int(sparts[1])


            return (sparts[0].lower(), val)
        else:
            return (sparts[0], True)


    return dict([_capabilities_kv(s) for s in data[1:] if s.strip() != ""])



async def send_initialization(
        writer: asyncio.StreamWriter,
        reader: asyncio.StreamReader
) -> dict[str, any]:
    send_message(writer, f"NICK {BOT_NAME}")
    send_message(writer, f"USER {BOT_NAME} 0 * :Arthurverse character phrases")
    await writer.drain()

    buffer = ""
    welcomed = False
    my_info = False
    capabilities = {}
    motd_end = False

    while True:
        if welcomed and motd_end:
            logging.info("entered into server")
            ret = {}

            if "bot" in capabilities:
                logging.info("server supports bot modeset")
                botmode = capabilities["bot"]
                ret["bot_modeline"] = f"MODE {BOT_NAME} +{botmode}"

            return ret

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
                    extracaps = parse_capabilities(data)
                    logging.info(f"server supports {repr(extracaps)}")
                    capabilities.update(extracaps)

                case 376: #RPL_ENDOFMOTD
                    motd_end = True
                case 422: #ERR_NOMOTD
                    motd_end = True


def parse_privmsg(data: str) -> (str, str):
    spaceidx = data.find(" :")
    channels = data[:spaceidx].split(",")
    msg = data[(spaceidx+2):]

    return (channels[0], msg)


async def awaited_task(writer: asyncio.StreamWriter, source_channel: str, tid: int):
    await asyncio.sleep(10)
    send_privmsg(writer, source_channel, f"tid {tid} answered after 10 seconds")

task_list = set()

async def check_command(writer: asyncio.StreamWriter, message: str, source_channel: str):
    mdata = message.split(" ")
    if mdata[0] != ("!" + BOT_NAME):
        return

    match mdata[1].lower():
        case "echo":
            mout = " ".join(mdata[2:])
            send_privmsg(writer, source_channel, mout)
        case "quote":
            await send_random_quote(writer, load_quotes(), source_channel)
        case "help":
            send_privmsg(writer, source_channel, "commands available: echo, quote, help, await")
        case "await":
            tid = random.randint(1, 100000)
            task = asyncio.create_task(awaited_task(writer, source_channel, tid))
            task_list.add(task)
            task.add_done_callback(task_list.discard)

            send_privmsg(writer, source_channel,
                         f"we'll be back in 10s, you can type other commands (tid: {tid})")

    await writer.drain()


def split_at80(text: str):
    """
    Split text into lines of more or less 80 characters
    (cutoff is at 70 to give some wiggle margin)
    """
    soutput = ""
    sinput = text

    CUTOUT = 70

    while len(sinput) > CUTOUT:
        nextspace = sinput.find(" ", CUTOUT)
        if nextspace < 0:
            break

        soutput += (sinput[:nextspace] + "\n")
        sinput = sinput[nextspace+1:]


    soutput += sinput
    return soutput.strip()


def choose_random_quote(quotelist: list[Quote]) -> str:
    randquote = random.choice(quotelist)
    formatted_text = "\"" + split_at80(randquote.text) + "\""

    return f"{formatted_text}\n\t\t--- {randquote.author}, \x1D{randquote.source}\x1D"


async def send_random_quote(writer: asyncio.StreamWriter, quotelist: list[Quote], source_channel: str):
    rdata = choose_random_quote(quotelist)
    rdata = rdata.replace("\t", 4*" ")

    for line in rdata.split("\n"):
        send_privmsg(writer, source_channel, line)

    await writer.drain()

async def show_welcome_message(writer: asyncio.StreamWriter, source_channel: str):
    await asyncio.sleep(1)
    send_privmsg(writer, source_channel, f"{BOT_NAME} is ready")
    send_privmsg(writer, source_channel, f"type \x02\x0304!{BOT_NAME} quote\x03\x02 for a random quote from the books")
    await writer.drain()


async def main_loop():
    reader, writer = await asyncio.open_connection(IRC_SERVER_URI, IRC_SERVER_PORT)
    print(f"connected to {IRC_SERVER_URI}:{IRC_SERVER_PORT}")

    confs = await send_initialization(writer, reader)

    bot_modeline = confs.get("bot_modeline")
    if bot_modeline is not None:
        send_message(writer, bot_modeline)

    channel_list = ",".join(["#"+c for c in CHANNELS])
    send_message(writer, f"JOIN {channel_list}")
    await writer.drain()

    buffer = ""

    try:
        task = asyncio.create_task(show_welcome_message(writer, "#" + CHANNELS[0]))
        task_list.add(task)
        task.add_done_callback(task_list.discard)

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
                    case "JOIN":
                        if BOT_NAME not in cmd.source.nickname:
                            params = cmd.params.split(" ")
                            await asyncio.sleep(0.01)
                            send_privmsg(writer, params[0], f"welcome, \x02{cmd.source.nickname}\x02")
                            send_privmsg(writer, params[0], f"\x0306one phrase for you\x03")
                            await send_random_quote(writer, load_quotes(), params[0])
                    

    except asyncio.CancelledError:
        print("C-c detected. Bye")

        send_message(writer, f"QUIT :interrupted by the user")
        await writer.drain()






def main() -> None:
    print("Hello from botphrases!")
    asyncio.run(main_loop())
