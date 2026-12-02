function dashboard(){ return {
  s:null, emissoes:[], tarefas:[], alertas:[], empresas:[], carregando:false, erro:'', timer:null,
  iniciar(){ this.carregar(); this.timer=setInterval(()=>this.carregar(),30000); },
  destroy(){ clearInterval(this.timer); },
  nomeEmpresa(id){ const e=this.empresas.find(x=>x.id===id); return e ? e.razao_social : '#'+id; },
  mesReferencia(){
    return new Date(this.s.referencia.inicio_mes+'T12:00:00-03:00').toLocaleDateString('pt-BR',{month:'long',year:'numeric',timeZone:'America/Sao_Paulo'});
  },
  dataReferencia(){
    return new Date(this.s.referencia.atualizado_em).toLocaleString('pt-BR',{timeZone:'America/Sao_Paulo'});
  },
  tempoEspera(segundos){
    if(segundos===null) return '—';
    if(segundos<60) return 'menos de 1 min';
    const minutos=Math.floor(segundos/60);
    if(minutos<60) return minutos+' min';
    const horas=Math.floor(minutos/60);
    if(horas<24) return horas+' h '+minutos%60+' min';
    return Math.floor(horas/24)+' d '+horas%24+' h';
  },
  async carregar(){
    if(this.carregando) return;
    this.carregando=true;
    try{
      const r=await Promise.allSettled([api('/api/status'),api('/api/emissao?limite=5'),api('/api/tarefas?limite=5'),api('/api/certificados/alertas'),api('/api/empresas?limite=100')]);
      if(r[0].status==='fulfilled'){
        this.s=r[0].value;
        this.erro=r.slice(1).some(x=>x.status==='rejected') ? 'Indicadores atualizados. Parte das listas de atividade não pôde ser atualizada.' : '';
      }else{
        this.erro=this.s ? 'Não foi possível atualizar os indicadores. Exibindo a última posição recebida, no horário abaixo.' : 'Não foi possível carregar os indicadores. Tente atualizar novamente.';
      }
      for(const [i,campo] of [[1,'emissoes'],[2,'tarefas'],[3,'alertas'],[4,'empresas']]){
        if(r[i].status==='fulfilled') this[campo]=r[i].value;
      }
    }finally{ this.carregando=false; }
  },
} }
