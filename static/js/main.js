document.addEventListener('DOMContentLoaded', function(){
  const opts = document.querySelectorAll('.option');
  const notice = document.getElementById('notice');
  const currentEl = document.getElementById('current');
  const fallbackForm = document.getElementById('fallback');
  const choiceField = document.getElementById('choice_field');

  function showNotice(text){
    if(!notice) return;
    notice.textContent = text;
    notice.style.display = 'block';
    setTimeout(()=>{ notice.style.display = 'none'; }, 2500);
  }

  opts.forEach(btn=>{
    btn.addEventListener('click', async (e)=>{
      const choice = btn.getAttribute('data-choice');
      // Try AJAX first
      try{
        const res = await fetch('/set', {
          method:'POST',
          headers: {'Content-Type':'application/json'},
          body: JSON.stringify({choice: choice})
        });
        if(res.ok){
          const jd = await res.json();
          if(jd.ok){
            if(currentEl) currentEl.textContent = jd.choice;
            showNotice('選択を反映しました: ' + jd.choice);
            return;
          }
        }
      }catch(err){
        // fallthrough to form submit
      }

      // Non-JS or AJAX failed fallback
      if(choiceField){
        choiceField.value = choice;
        fallbackForm.submit();
      }
    });
  });
});
// Small client-side enhancement: smooth flash removal
window.addEventListener('DOMContentLoaded', () => {
  const flashes = document.querySelectorAll('.flash');
  if (flashes.length) {
    setTimeout(() => flashes.forEach(f => f.style.display = 'none'), 4000);
  }
});
