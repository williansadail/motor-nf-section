function sincronizacao() {
  return {
    pgEmpresas:estadoListagem(), pgDocumentos:estadoListagem(), empresaDocumentos:null, atual:null, ativa:false, workerVivo:null,
    familiasEmpresa(e){ return Array.isArray(e.documentos_controlados) ? e.documentos_controlados : ['nfse']; },
    fmtCnpjSincronizacao(v){ const c=String(v || '').toUpperCase().replace(/[.\/\-\s]/g,''); return /^[A-Z0-9]{12}\d{2}$/.test(c) ? c.replace(/^(.{2})(.{3})(.{3})(.{4})(.{2})$/, '$1.$2.$3/$4-$5') : c; },
    rotuloFamilia(c){ return {nfse:'NFS-e',nfe:'NF-e',cte:'CT-e',mdfe:'MDF-e'}[c] || c; },
    documentosEmpresa(e){ return this.familiasEmpresa(e).map(c=>this.rotuloFamilia(c)).join(' · ') || 'Nenhum selecionado'; },
    atualizandoControlesNfe:[], reconciliandoControlesNfe:[],
    temControleNfe(e){ return this.familiasEmpresa(e).includes('nfe') && !!e.controle_nfe; },
    consultaNfeBloqueada(e){
      const familias=this.familiasEmpresa(e);
      return familias.length===1 && familias[0]==='nfe' && e.controle_nfe?.pode_consultar===false;
    },
    estadoControleNfe(controle){
      return {liberada:{rotulo:'NF-e · Consulta liberada',classe:'ok'},aguardando:{rotulo:'NF-e · Aguardando próxima consulta',classe:'warn'},revisao:{rotulo:'NF-e · Revisão necessária',classe:'warn'}}[controle?.estado] || {rotulo:'NF-e · Situação da consulta',classe:''};
    },
    tituloSincronizacao(e){
      if(!this.familiasEmpresa(e).length) return 'Selecione documentos no cadastro do emitente';
      if(!e.certificado) return 'Cadastre um certificado em Emitentes para sincronizar';
      if(this.consultaNfeBloqueada(e)) return e.controle_nfe.mensagem || 'Aguarde a liberação da consulta de NF-e';
      if(this.temControleNfe(e) && e.controle_nfe.pode_consultar===false) return 'Sincronizar os demais documentos habilitados. A consulta de NF-e permanece suspensa.';
      return 'Sincronizar os documentos habilitados deste emitente';
    },
    mensagemFamilia(d){
      const mensagem=typeof d.mensagem==='string' ? d.mensagem.trim() : '';
      return mensagem && mensagem!==String(d.erro || '').trim() ? mensagem : '';
    },
    async atualizarControleNfe(e){
      if(this.atualizandoControlesNfe.includes(e.id)) return false;
      this.atualizandoControlesNfe.push(e.id);
      try {
        const atualizada=await api('/api/empresas/'+e.id);
        const indice=this.pgEmpresas.lista.findIndex(item=>item.id===e.id);
        if(indice>=0) this.pgEmpresas.lista.splice(indice,1,atualizada);
        return true;
      } catch(erro){ toast('Não foi possível atualizar a situação da NF-e. '+erro.message,'err'); return false; }
      finally { this.atualizandoControlesNfe=this.atualizandoControlesNfe.filter(id=>id!==e.id); }
    },
    async reconciliarControleNfe(e){
      if(e.controle_nfe?.reconciliacao_disponivel!==true || this.reconciliandoControlesNfe.includes(e.id)) return;
      this.reconciliandoControlesNfe.push(e.id);
      try {
        const confirmado=await confirmar({titulo:'Reconciliar continuidade da NF-e?',
          texto:'A captura de '+e.razao_social+' continuará a partir da posição oficial registrada pela SEFAZ. Documentos anteriores a essa posição precisam ser conferidos nos XMLs e arquivos disponíveis. Se houver outro sistema, importe de lá os documentos que faltarem. A reconciliação não remove a espera e não consulta novas notas. '+(e.controle_nfe.aviso_historico || ''),
          rotuloOk:'Reconciliar continuidade'});
        if(!confirmado) return;
        await api('/api/documentos-fiscais/controle-nfe/'+e.id+'/reconciliar',{method:'POST',body:{confirmo_continuidade:true}});
        const atualizou=await this.atualizarControleNfe(e);
        if(!atualizou){ toast('Continuidade reconciliada. Atualize a situação da NF-e para consultar o estado atual.','warn'); return; }
        toast('Continuidade reconciliada. Respeite a próxima consulta e confira os XMLs e arquivos anteriores. Se houver outro sistema, importe de lá os documentos que faltarem.');
      } catch(erro){ toast('Não foi possível reconciliar a continuidade da NF-e. '+erro.message,'err'); }
      finally { this.reconciliandoControlesNfe=this.reconciliandoControlesNfe.filter(id=>id!==e.id); }
    },
    async retomarControleNfe(e){
      if(e.controle_nfe?.retomada_disponivel!==true || this.reconciliandoControlesNfe.includes(e.id)) return;
      this.reconciliandoControlesNfe.push(e.id);
      try {
        const confirmado=await confirmar({titulo:'Retomar NF-e após revisão?',
          texto:'Confirme que conferiu a captura e a configuração de '+e.razao_social+'. A retomada mantém a posição dos documentos, não consulta novas notas e não antecipa o intervalo de espera. Se o consumo indevido se repetir, a captura voltará à revisão com uma espera maior.',
          rotuloOk:'Confirmar revisão e retomar'});
        if(!confirmado) return;
        await api('/api/documentos-fiscais/controle-nfe/'+e.id+'/revisar',{method:'POST',body:{confirmo_continuidade:true}});
        const atualizou=await this.atualizarControleNfe(e);
        toast(atualizou ? 'Revisão registrada. A situação da NF-e foi atualizada; nenhuma consulta foi disparada.' : 'Revisão registrada. Atualize a situação da NF-e para consultar o estado atual.',atualizou ? 'ok' : 'warn');
      } catch(erro){ toast('Não foi possível registrar a revisão da NF-e. '+erro.message,'err'); }
      finally { this.reconciliandoControlesNfe=this.reconciliandoControlesNfe.filter(id=>id!==e.id); }
    },
    ultimaSincronizacao(sync){
      if(sync.familia==='nfe'){
        const espera=sync.status==='aguardando', erro=sync.status==='erro';
        return {texto:'NF-e · '+(espera ? 'Em espera' : erro ? 'Falha · '+fmtDataHora(sync.fim) : fmtDataHora(sync.fim)),
          classe:espera ? 'warn' : erro ? 'err' : '',
          titulo:[sync.erro,sync.proxima_consulta_em ? 'Próxima consulta: '+fmtDataHora(sync.proxima_consulta_em) : ''].filter(Boolean).join(' · ')};
      }
      return {texto:fmtDataHora(sync.fim)+(sync.sucesso ? ' · +'+sync.notas_novas+' notas' : ' · Falha'),classe:sync.sucesso ? '' : 'err',titulo:sync.erro || ''};
    },
    get resultadosFamilias(){
      const resultado=this.atual?.resultado;
      const empresas=Array.isArray(resultado?.empresas) ? resultado.empresas : resultado?.documentos ? [resultado] : [];
      return empresas.flatMap((e,i)=>(e.documentos || []).map((d,j)=>({...d,chave:(e.empresa_id || i)+':'+d.familia+':'+j,empresa:e.empresa || e.razao_social || 'Emitente'})));
    },
    estadoFamilia(d){
      return {concluida:{rotulo:'Concluída',classe:'ok'},aguardando:{rotulo:'Aguardando próxima consulta',classe:'warn'},erro:{rotulo:'Falha',classe:'err'},cancelada:{rotulo:'Interrompida',classe:'warn'},desabilitada:{rotulo:'Desabilitada',classe:''}}[d.status] || {rotulo:'Em processamento',classe:''};
    },
    async consultarDocumentos(e){
      if(this.empresaDocumentos?.id!==e.id){
        ++this.pgDocumentos._listaVersao;
        this.pgDocumentos=estadoListagem();
      }
      this.empresaDocumentos={id:e.id,nome:e.razao_social};
      await this.buscarDocumentos();
      this.$refs?.documentosCapturados?.scrollIntoView({block:'start',behavior:'smooth'});
    },
    buscarDocumentos(){
      if(!this.empresaDocumentos) return;
      return consultarListagem(this.pgDocumentos,'/api/documentos-fiscais','itens',{empresa_id:this.empresaDocumentos.id,familia:'nfe'},0);
    },
    irDocumentos(offset,limite){ return mudarPaginaListagem(this.pgDocumentos,offset,limite,this.$refs.listagemDocumentos); },
    limparDocumentos(){ ++this.pgDocumentos._listaVersao; this.pgDocumentos=estadoListagem(); this.empresaDocumentos=null; },
    arquivosDocumento(d){
      return (d.arquivos || []).filter(a=>a.status==='processada' && typeof a.download_url==='string' && /^\/api\/documentos-fiscais\/[^?#]+\/arquivos\/[^?#]+(?:\?[^#]*)?$/.test(a.download_url));
    },
    nivelDocumento(d){ return d.nivel_informacao==='completo' ? 'XML completo' : d.nivel_informacao==='resumo' ? 'Resumo — XML completo indisponível' : 'Informação parcial'; },
    buscaEmpresa:'', iniciando:false, cancelando:false, carregandoAtual:false, erroAcompanhamento:'', _timer:null, _pollEmCurso:false, _pollVersao:0,
    get empresas(){ return this.pgEmpresas.lista; },
    resumoAtual(){
      const r=this.atual?.resumo;
      if(!r) return '';
      if(this.ativa || ['aguardando','sem_documentos'].includes(r.codigo) || !r.empresas?.processadas || this.resultadosFamilias.some(d=>d.status==='aguardando')) return r.mensagem;
      const e=r.empresas;
      return [[e.sucesso,'com sucesso'],[e.falhas,'com falha'],[e.interrompidas,'interrompidas'],[e.nao_processadas,'não processadas']].filter(([n])=>n>0).map(([n,rotulo])=>n+' '+rotulo).join(' · ') || r.mensagem;
    },
    async iniciar(){
      await Promise.all([this.buscarEmpresas(),this.poll()]);
      this._timer=setInterval(()=>this.poll(),5000);
    },
    buscarEmpresas(){ return consultarListagem(this.pgEmpresas,'/api/empresas','itens',{q:this.buscaEmpresa.trim()},0); },
    irEmpresas(offset,limite){ return mudarPaginaListagem(this.pgEmpresas,offset,limite,this.$refs.listagemEmpresas); },
    async poll(){
      if(this._pollEmCurso || this.iniciando) return;
      const versao=++this._pollVersao;
      this._pollEmCurso=true; this.carregandoAtual=true;
      try {
        const [ativas,saude]=await Promise.all([api('/api/tarefas?ativas=true'),api('/api/status')]);
        const anterior=this.atual, estavaAtiva=this.ativa;
        const atual=ativas[0] || (await api('/api/tarefas?limite=1'))[0] || null;
        if(versao!==this._pollVersao) return;
        this.workerVivo=saude.saude.worker_vivo;
        this.atual=atual; this.ativa=ativas.length>0; this.erroAcompanhamento='';
        if(estavaAtiva && !this.ativa && anterior){
          const encerrada=anterior?.id===atual?.id ? atual : await api('/api/tarefas/'+anterior.id);
          if(encerrada) toast(encerrada.resumo.mensagem,encerrada.resumo.classe || 'warn');
          const consulta=this.pgEmpresas._consultaLista;
          await consultarListagem(this.pgEmpresas,'/api/empresas','itens',consulta?.filtros || {},this.pgEmpresas.offset);
          if(this.empresaDocumentos) await this.buscarDocumentos();
        }
      } catch(e){ if(versao===this._pollVersao) this.erroAcompanhamento='Não foi possível atualizar o acompanhamento. '+e.message; }
      finally { this._pollEmCurso=false; this.carregandoAtual=false; }
    },
    async disparar(url){
      if(this.iniciando) return;
      this.iniciando=true; ++this._pollVersao;
      let enfileirada=null;
      try {
        const r=await api(url,{method:'POST'});
        enfileirada=r.tarefa_id; this.ativa=true;
        this.atual=await api('/api/tarefas/'+r.tarefa_id); this.ativa=this.atual.ativa;
        toast('Tarefa #'+r.tarefa_id+' na fila.');
      } catch(e){
        if(enfileirada) this.erroAcompanhamento='Tarefa #'+enfileirada+' criada. Aguardando a atualização do acompanhamento. '+e.message;
        else toast(e.message,'err');
      }
      finally { this.iniciando=false; }
    },
    async cancelar(){
      if(!this.atual?.ativa || this.atual.cancelar_solicitado || this.cancelando) return;
      this.cancelando=true;
      try { await api('/api/tarefas/'+this.atual.id+'/cancelar',{method:'POST'}); await this.poll(); toast('Interrupção solicitada.'); }
      catch(e){ toast(e.message,'err'); }
      finally{this.cancelando=false;}
    },
    destroy(){++this._pollVersao; clearInterval(this._timer);},
  };
}
