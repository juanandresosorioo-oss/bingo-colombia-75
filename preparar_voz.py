import asyncio
from pathlib import Path
import edge_tts
ROOT=Path(__file__).with_name('voz'); ROOT.mkdir(exist_ok=True)
phrases={'bienvenida':'¡Quiubo pues, mi gente! Bienvenidos al Bingo Colombia. ¡Que ruede la suerte!','ganador':'¡Ave María, pues! ¡Tenemos bingo! ¡Felicitaciones!'}
for n in range(1,76):
 letter=['be','i','ene','ge','o'][(n-1)//15]
 phrases[str(n)]=f'{["¡Oigan pues!", "¡Ahí les va!", "¡Pilas, mi gente!", "¡Eso pues!"][n%4]} {letter}, {n}.'
async def main():
 for key,phrase in phrases.items():
  dest=ROOT/(key+'.mp3')
  if dest.exists() and dest.stat().st_size>100: continue
  tmp=dest.with_suffix('.tmp')
  for attempt in range(3):
   try:
    await edge_tts.Communicate(phrase,'es-CO-GonzaloNeural',rate='+5%').save(str(tmp)); tmp.replace(dest); print(f'Voz lista: {key}',flush=True); break
   except Exception as e:
    if attempt==2: raise
    await asyncio.sleep(2)
 print('¡Voces listas!')
asyncio.run(main())
