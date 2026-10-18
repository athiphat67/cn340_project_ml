const logos={
  ADVANC:'./dashboard/logos/ADVANC.svg',KBANK:'./dashboard/logos/KBANK.svg',
  BBL:'./dashboard/logos/BBL.svg',KTB:'./dashboard/logos/KTB.svg',
  SCB:'./dashboard/logos/SCB.svg',TRUE:'./dashboard/logos/TRUE.svg',TTB:'./dashboard/logos/TTB.svg',
};

function symbolIdentity(symbol,tagName='span'){
  const code=String(symbol||'?'),identity=document.createElement(tagName);identity.className='symbol-identity';
  const mark=document.createElement('span');mark.className='symbol-mark';mark.setAttribute('aria-hidden','true');
  const fallback=document.createElement('span');fallback.className='symbol-fallback';fallback.textContent=code.slice(0,2);mark.append(fallback);
  if(logos[code]){const image=document.createElement('img');image.className='symbol-logo';image.src=logos[code];image.alt='';image.setAttribute('aria-hidden','true');image.addEventListener('error',()=>{image.remove();mark.classList.remove('has-logo');});mark.classList.add('has-logo');mark.append(image);}
  const label=document.createElement('span');label.className='symbol-identity-label';label.textContent=symbol||'Unknown symbol';identity.append(mark,label);return identity;
}

export { symbolIdentity };
