import logging
import re


class OcultarLinkAtivacao(logging.Filter):
    caminho = re.compile(r'/ativar-conta/[^\s"?#]+')

    def filter(self, record):
        mensagem = record.getMessage()
        if '/ativar-conta/' in mensagem:
            record.msg = self.caminho.sub('/ativar-conta/[oculto]/', mensagem)
            record.args = ()
        return True
