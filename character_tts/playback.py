import platform
import shutil
import subprocess


class Playback:
    def __init__(self, process=None, stopper=None):
        self.process = process
        self.stopper = stopper

    def wait(self):
        if self.process:
            self.process.wait()

    def stop(self):
        if self.stopper:
            self.stopper()
        if self.process and self.process.poll() is None:
            self.process.terminate()


def play_async(path):
    """再生を開始し、停止可能なハンドルを返す。"""
    system = platform.system()
    if system == 'Darwin':
        return Playback(subprocess.Popen(['afplay', str(path)]))
    if system == 'Windows':
        import winsound
        winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC)
        return Playback(stopper=lambda: winsound.PlaySound(None, winsound.SND_PURGE))
    for command in (['paplay'], ['aplay'], ['ffplay', '-nodisp', '-autoexit', '-loglevel', 'error']):
        if shutil.which(command[0]):
            return Playback(subprocess.Popen([*command, str(path)]))
    raise RuntimeError('再生コマンドがありません。WAVを手動で開くか、paplay等を導入してください。')


def play(path):
    system = platform.system()
    if system == 'Darwin':
        subprocess.run(['afplay', str(path)], check=True)
    elif system == 'Windows':
        import winsound
        winsound.PlaySound(str(path), winsound.SND_FILENAME)
    else:
        for command in (['paplay'], ['aplay'], ['ffplay', '-nodisp', '-autoexit', '-loglevel', 'error']):
            if shutil.which(command[0]):
                subprocess.run([*command, str(path)], check=True)
                return
        raise RuntimeError('再生コマンドがありません。WAVを手動で開くか、paplay等を導入してください。')
