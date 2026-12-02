function logsTarefas(){
  const vazio=()=>({q:'',tipo:'',status_execucao:'',resultado_sync:'',criado_de:'',criado_ate:''});
  let origem=null;
  return {
    ...estadoListagem(), f:vazio(), erroFiltro:'', detalhe:null, idAberto:null,
    carregandoDetalhe:false, erroDetalhe:'', _detalheVersao:0,
    selecionadas:[], repetindo:false, erroRepetir:'',
    async iniciar(){
      const p=new URLSearchParams(location.search);
      for(const k of Object.keys(this.f)) this.f[k]=p.get(k) || '';
      this.limite=limiteListagem(p.get('limite') || 25);
      await this.buscar(Number(p.get('offset')) || 0);
      if(/^\d+$/.test(p.get('tarefa') || '')) await this.abrir(Number(p.get('tarefa')));
    },
    async buscar(offset=0){
      this.erroFiltro='';
      if(this.f.criado_de && this.f.criado_ate && this.f.criado_de>this.f.criado_ate){
        this.erroFiltro='A data inicial deve ser anterior ou igual à final.'; return false;
      }
      const filtros=Object.fromEntries(Object.entries(this.f).filter(([,v])=>v.trim()).map(([k,v])=>[k,v.trim()]));
      const ok=await consultarListagem(this,'/api/tarefas','itens',{...filtros,resumido:true},offset);
      if(ok) this.atualizarURL();
      return ok;
    },
    async ir(offset,limite){
      const ok=await mudarPaginaListagem(this,offset,limite,this.$refs.listagem);
      if(ok) this.atualizarURL();
      return ok;
    },
    limpar(){this.f=vazio(); return this.buscar();},
    filtrosAplicados(){
      const f=this._consultaLista?.filtros;
      if(!f) return '';
      const estados={pendente:'Na fila',executando:'Em andamento',concluida:'Finalizadas',erro:'Erro de execução',cancelada:'Interrompidas'};
      return [f.q ? 'Pesquisa: '+f.q : '', f.tipo ? MAPAS.tarefa_rotulo[f.tipo] || f.tipo : '',estados[f.status_execucao] || '',f.resultado_sync ? 'Sincronizações com falhas' : '', f.criado_de ? 'Desde '+fmtData(f.criado_de) : '',f.criado_ate ? 'Até '+fmtData(f.criado_ate) : ''].filter(Boolean).join(' · ') || 'Todo o histórico';
    },
    atualizarURL(){
      const p=new URLSearchParams();
      for(const [k,v] of Object.entries(this._consultaLista?.filtros || {})) if(k!=='resumido') p.set(k,v);
      if(this.offset) p.set('offset',this.offset);
      if(this.limite!==25) p.set('limite',this.limite);
      if(this.idAberto) p.set('tarefa',this.idAberto);
      history.replaceState(null,'',location.pathname+(p.size ? '?'+p : ''));
    },
    async abrir(id){
      const versao=++this._detalheVersao;
      if(this.idAberto!==id){this.detalhe=null; this.selecionadas=[]; this.erroRepetir='';}
      this.idAberto=id; this.carregandoDetalhe=true; this.erroDetalhe='';
      if(!this.$refs.painel.open){origem=document.activeElement; this.$refs.painel.showModal(); document.documentElement.classList.add('nota-aberta');}
      this.atualizarURL();
      try {const r=await api('/api/tarefas/'+id); if(versao===this._detalheVersao){this.detalhe=r; this.selecionadas=[]; this.erroRepetir='';}}
      catch(e){if(versao===this._detalheVersao) this.erroDetalhe='Não foi possível carregar o resultado. '+e.message;}
      finally{if(versao===this._detalheVersao) this.carregandoDetalhe=false;}
    },
    fecharSeFora(evento){
      const painel=this.$refs.painel;
      if(evento.target!==painel) return;
      const r=painel.getBoundingClientRect();
      if(evento.clientX<r.left || evento.clientX>r.right || evento.clientY<r.top || evento.clientY>r.bottom) this.fechar();
    },
    fechar(){
      ++this._detalheVersao; this.$refs.painel.close(); document.documentElement.classList.remove('nota-aberta');
      this.detalhe=null; this.idAberto=null; this.erroDetalhe=''; this.carregandoDetalhe=false;
      this.atualizarURL(); this.$nextTick(()=>{if(origem?.isConnected) origem.focus({preventScroll:true});});
    },
    resultadoEmpresa(r){
      if(r.cancelado || r.erro==='Cancelado pelo usuário') return {rotulo:'Interrompida',classe:'warn'};
      if((r.sucesso??r.ok)===true) return {rotulo:'Concluída',classe:'ok'};
      if((r.sucesso??r.ok)===false) return {rotulo:'Falha',classe:'err'};
      return {rotulo:'Resultado indisponível',classe:'warn'};
    },
    async repetir(){
      if(this.repetindo || !this.selecionadas.length || !this.detalhe?.recuperacao) return;
      const id=this.idAberto, versao=this._detalheVersao;
      const empresas=this.detalhe.recuperacao.empresas.filter(r=>r.elegivel && this.selecionadas.includes(r.empresa_id));
      if(!empresas.length) return;
      this.repetindo=true; this.erroRepetir='';
      try {
        const ok=await confirmar({titulo:'Repetir sincronização das falhas?',texto:'Será criada uma nova tarefa para '+empresas.length+' empresa(s): '+empresas.map(r=>r.empresa).join('; ')+'. A consulta retoma do último NSU salvo. Confira a causa da falha antes de continuar.',rotuloOk:'Criar nova tentativa'});
        if(!ok || id!==this.idAberto || versao!==this._detalheVersao) return;
        const r=await api('/api/tarefas/'+id+'/repetir',{method:'POST',body:{empresa_ids:empresas.map(e=>e.empresa_id)}});
        toast('Tentativa #'+r.tarefa_id+' registrada. Aguarda processamento do worker.');
        if(id===this.idAberto && versao===this._detalheVersao){
          this.detalhe.recuperacao.tentativa_id=r.tarefa_id;
          for(const e of this.detalhe.recuperacao.empresas) if(empresas.some(es=>es.empresa_id===e.empresa_id)){
            e.tentativa_id=r.tarefa_id; e.elegivel=false; e.bloqueio='Nova tentativa #'+r.tarefa_id+' registrada. Consulte o resultado dela.';
          }
          this.selecionadas=[];
        }
      } catch(e){if(id===this.idAberto && versao===this._detalheVersao) this.erroRepetir='Não foi possível confirmar a nova tentativa. '+e.message+' Você pode tentar novamente; a mesma seleção não cria uma tarefa duplicada.';}
      finally {this.repetindo=false;}
    },
    destroy(){++this._detalheVersao; document.documentElement.classList.remove('nota-aberta');},
  };
}
