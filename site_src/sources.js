/* Sources page: the search box and the two filters over the licence table. */
(function(){
  var q=document.getElementById('q'), l=document.getElementById('lane'), u=document.getElementById('use'), s=document.getElementById('shown');
  var rows=[].slice.call(document.querySelectorAll('#reg tbody tr'));
  function f(){
    var t=q.value.toLowerCase(), n=0;
    rows.forEach(function(r){
      var ok=(!l.value||r.dataset.lane===l.value)&&(!u.value||r.dataset.use===u.value)&&(!t||r.textContent.toLowerCase().indexOf(t)>=0);
      r.hidden=!ok; if(ok)n++;
    });
    s.textContent=n+' of '+rows.length+' sources shown';
  }
  [q,l,u].forEach(function(x){x.addEventListener('input',f);}); f();
})();
