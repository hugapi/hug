if (navigator.clipboard) for (const block of document.querySelectorAll('pre')) {
  const button = document.createElement('button');
  button.textContent = document.documentElement.lang === 'es' ? 'Copiar' : 'Copy';
  button.onclick = async () => {
    try {
      await navigator.clipboard.writeText(block.querySelector('code').textContent);
      button.textContent = '✓';
    } catch {
      button.textContent = 'Select code';
      window.getSelection().selectAllChildren(block.querySelector('code'));
    }
  };
  block.append(button);
}
