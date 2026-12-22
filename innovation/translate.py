"""Offline translation of changed public descriptions. No credentials or remote inference."""
import hashlib, json, re, sys, zipfile
from pathlib import Path

MODEL_HASH='433e7c4f034d87fbe2353161e05f18646d7999452f801a4e1f0378522b9850ab'
HAN=re.compile('[一-龥]')

def translate(data, archive):
    path=Path(archive)
    if hashlib.sha256(path.read_bytes()).hexdigest()!=MODEL_HASH:
        raise ValueError('Unexpected translation model')
    import ctranslate2
    import sentencepiece as sp
    with zipfile.ZipFile(path) as z:
        z.extractall(path.parent)
    root=path.parent/'translate-en_zh-1_9'
    processor=sp.SentencePieceProcessor(model_file=str(root/'sentencepiece.model'))
    engine=ctranslate2.Translator(str(root/'model'),device='cpu',intra_threads=3)
    pending={}
    for product in data['products']:
        for s in product['signals']:
            original=s['summary'].strip()
            if s.get('zh') or len(HAN.findall(original))>=5 or not original:
                continue
            text=re.split(r'(?<=[.!?])\s+(?=[A-Z])',original,maxsplit=1)[0]
            pending.setdefault(text,[]).append(s)
    texts=list(pending)
    for i in range(0,len(texts),24):
        batch=texts[i:i+24]
        tokens=[processor.encode(t,out_type=str) for t in batch]
        output=engine.translate_batch(tokens,beam_size=3,max_decoding_length=128)
        for text,result in zip(batch,output):
            value=processor.decode(result.hypotheses[0]).strip()
            if len(HAN.findall(value))<4 or '??' in value or len(value)>125 or re.search(r'(.{2,})\1{3}',value):
                continue
            if not set(re.findall(r'\d+',value))<=set(re.findall(r'\d+',text)):
                continue
            for signal in pending[text]:
                signal["zh"]=value.replace("▁"," ").strip()
    print('Translation candidates',len(texts),flush=True)

if __name__=='__main__':
    target=Path(__file__).with_name('catalog.json')
    data=json.loads(target.read_bytes())
    translate(data,sys.argv[1])
    tmp=target.with_suffix('.tmp')
    tmp.write_text(json.dumps(data,ensure_ascii=False,separators=(',',':'))+'\n')
    tmp.replace(target)
