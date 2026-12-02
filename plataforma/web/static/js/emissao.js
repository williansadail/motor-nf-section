function emissao(){
  const enderecoVazio = () => ({logradouro:'', numero:'', complemento:'', bairro:'', codigo_municipio:'', cep:'', pais:'', codigo_postal:'', cidade:'', estado:''});
  const pessoaVazia = () => ({documento:'', nif:'', motivo_sem_nif:'1', nome:'', email:'', telefone:'', inscricao_municipal:'', endereco: enderecoVazio()});
  const comExtVazio = () => ({modo_prestacao:'1', vinculo:'0', moeda:'', valor_moeda:'', mecanismo_prestador:'01', mecanismo_tomador:'01', movimentacao_bens:'1', numero_di:'', numero_re:'', enviar_mdic:'0'});
  const num = (v) => (v === '' || v === null || v === undefined) ? undefined : String(v);
  const dec = (v) => { const n = parseFloat(String(v ?? '').replace(',', '.')); return isNaN(n) ? 0 : n; };
  // formulário → payload de uma pessoa: identificação conforme a localização, endereço só se marcado, vazios removidos
  const pessoaPayload = (f, onde, comEndereco) => {
    const t = JSON.parse(JSON.stringify(f));
    if (onde === 'br') { delete t.nif; delete t.motivo_sem_nif; }
    else if (onde === 'ext') { delete t.documento; delete t.motivo_sem_nif; }
    else { delete t.documento; delete t.nif; }
    if (!t.documento && !t.nif && !t.motivo_sem_nif) return null;
    if (!comEndereco) delete t.endereco;
    else { for (const k of Object.keys(t.endereco)) if (t.endereco[k] === '') delete t.endereco[k]; if (onde === 'br') delete t.endereco.pais; }
    for (const k of ['email','telefone','inscricao_municipal']) if (!t[k]) delete t[k];
    return t;
  };
  // só escalares: objetos e listas têm tratamento próprio
  const copiar = (destino, fonte) => { if (!fonte) return;
    for (const k of Object.keys(destino))
      if (fonte[k] !== undefined && fonte[k] !== null && typeof fonte[k] !== 'object') destino[k] = fonte[k]; };
  // payload → formulário de uma pessoa; devolve os estados que a tela deriva (onde está, se tem endereço)
  const pessoaFormulario = (destino, fonte) => {
    copiar(destino, fonte); copiar(destino.endereco, fonte && fonte.endereco);
    return {onde: fonte && fonte.nif ? 'ext' : (fonte && fonte.motivo_sem_nif ? 'semnif' : 'br'), comEndereco: !!(fonte && fonte.endereco)};
  };
  const lista = (pares) => pares.map(([codigo, descricao]) => ({codigo, descricao}));
  const vazio = () => ({
    tomador: pessoaVazia(),
    servico: {codigo_tributacao_nacional:'', codigo_tributacao_municipal:'', descricao:'', nbs:'', municipio_prestacao:'', pais_prestacao:'', informacoes_complementares:'', responsabilidade_tecnica:'', documento_referencia:'', numero_pedido:'', itens_pedido:''},
    valores: {valor_servico:'', valor_recebido:'', desconto_incondicionado:'', desconto_condicionado:'', deducao_valor:''},
    tributacao_municipal: {tributacao_issqn:'1', tipo_retencao_issqn:'1', aliquota:'', tipo_imunidade:'0', pais_resultado:'', regime_especial:'0'},
    tributacao_federal: {pis_cofins: {cst:'00', tipo_retencao:'0', base_calculo:'', aliquota_pis:'', aliquota_cofins:'', valor_pis:'', valor_cofins:''}, retencao_irrf:'', retencao_csll:'', retencao_inss:''},
    total_tributos: {modo:'percentual_sn', percentual_sn:'', federal:'', estadual:'', municipal:''},
    competencia: '', referencia_externa: '',
  });
  const tabelasVazias = () => ({ind_op: [], cst: [], classes: [], tp_ente_gov: [], tp_oper: [], tp_ree_rep_res: [], tipo_chave_dfe: [],
    ind_op_imovel: [], ind_op_exige_tomador: [], subitens_tp_oper: [], subitens_construcao_sem_imovel: [],
    pis_cofins_cst: [{codigo:'00', descricao:'Nenhum'}], tp_ret_pis_cofins: [{codigo:'0', descricao:'PIS/COFINS/CSLL não retidos'}],
    reg_esp_trib: [{codigo:'0', descricao:'Nenhum'}]});
  return {
    ...validacaoEmissao(),
    ...rascunhosEmissao(),
    get ocupadoFormulario(){return this.formularioOcupado();},
    get alterado(){return this.formularioAlterado();},
    empresas: [], empresaId: '', empresa: null, seq: {ultimo_numero: 0}, p: vazio(), comEndereco: false, tomadorOnde: 'br',
    busca: {ocupado: false, origem: ''},
    comIntermediario: false, interm: pessoaVazia(), intermOnde: 'br', intermComEndereco: false,
    destOnde: 'br', destComEndereco: false,
    servicoId: '', nbsBusca: '', nbsSugestoes: [], nbsDescricao: '',
    comExt: comExtVazio(),
    exig: {ativa: 'nao', tipo: '1', processo: ''},
    bmAtivo: 'nao', bm: {numero: '', modo: '', valor: '', percentual: ''},
    reemb: [],
    tabelas: tabelasVazias(),
    // grupos recolhíveis: o que ficou aberto é lembrado neste navegador (conveniência por usuário)
    grupos: (() => { try { return JSON.parse(localStorage.getItem('nfse.emissao.grupos') || '{}'); } catch(e){ return {}; } })(),
    grupoAberto(id){ return this.grupos[id] !== false; },
    lembrarGrupo(id, aberto){ this.grupos[id] = !!aberto; try { localStorage.setItem('nfse.emissao.grupos', JSON.stringify(this.grupos)); } catch(e){} },
    abrirTodos(v){ for (const id of ['geral','prestador','tomador','servico','valores','municipal','federal','ibscbs','totais']) this.lembrarGrupo(id, v); },
    // resumo de cada grupo no cabeçalho, para orientar quando está recolhido
    resumoGeral(){ return (this.ibscbs ? 'com IBS/CBS' : 'sem IBS/CBS') + (this.ibscbs && this.ibscbs.compraGov ? ' · compra governamental' : ''); },
    resumoTomador(){ const t = this.p.tomador; const nome = t.nome || (t.documento || t.nif ? 'identificado' : 'sem tomador');
      return nome + (this.comIntermediario ? ' · com intermediário' : '') + (this.ibscbs && this.ibscbs.ind_dest === '1' ? ' · destinatário distinto' : ''); },
    resumoServico(){ const c = this.p.servico.codigo_tributacao_nacional; if (!c) return 'escolha o serviço';
      return this.fmtSubitem(c) + (this.p.servico.nbs ? ' · NBS '+this.fmtNbs(this.p.servico.nbs) : '') + (this.p.competencia ? ' · '+fmtData(this.p.competencia) : '') + (this.exportacao() ? ' · exportação' : ''); },
    resumoValores(){ const v = this.p.valores.valor_servico; return v ? fmtMoeda(v) + (this.deducaoModo !== 'nenhuma' ? ' · com dedução' : '') : 'valor não informado'; },
    resumoMunicipal(){ const tm = this.p.tributacao_municipal; const trib = {'1':'tributável','2':'imunidade','3':'exportação','4':'não incidência'}[tm.tributacao_issqn];
      return trib + (tm.tipo_retencao_issqn !== '1' ? ' · ISS retido' : '') + (tm.aliquota ? ' · '+String(tm.aliquota).replace('.', ',')+'%' : '') + (tm.regime_especial && tm.regime_especial !== '0' ? ' · regime especial '+tm.regime_especial : ''); },
    resumoFederal(){ const tf = this.p.tributacao_federal; const ret = ['retencao_irrf','retencao_csll','retencao_inss'].some(k => tf[k]);
      return 'CST '+tf.pis_cofins.cst+' · retenção '+tf.pis_cofins.tipo_retencao + (ret ? ' · com valores retidos' : ''); },
    resumoIbscbs(){ const ib = this.ibscbs; if (!ib) return ''; return (ib.cst ? 'CST '+ib.cst : 'CST —') + (ib.cclass_trib ? ' · '+ib.cclass_trib : '') + (this.reemb.length ? ' · '+this.reemb.length+' doc. referenciado(s)' : ''); },
    resumoTotais(){ const tt = this.p.total_tributos; return {percentual_sn: '% do Simples' + (tt.percentual_sn ? ' '+String(tt.percentual_sn).replace('.', ',')+'%' : ''), valores: 'em valores', nao_informar: 'não informar'}[tt.modo]; },
    // enumerações do XSD 1.01 (TCComExterior)
    MODOS_PRESTACAO: lista([['0','desconhecido (nota de origem)'],['1','transfronteiriço'],['2','consumo no Brasil'],['3','movimento temporário de pessoas físicas'],['4','consumo no exterior']]),
    VINCULOS: lista([['0','sem vínculo com o tomador'],['1','controlada'],['2','controladora'],['3','coligada'],['4','matriz'],['5','filial ou sucursal'],['6','outro vínculo'],['9','desconhecido']]),
    MEC_PRESTADOR: lista([['00','desconhecido'],['01','nenhum'],['02','ACC — adiantamento sobre contrato de câmbio'],['03','ACE — adiantamento sobre cambiais entregues'],['04','BNDES-Exim pós-embarque'],['05','BNDES-Exim pré-embarque'],['06','FGE — fundo de garantia à exportação'],['07','PROEX equalização'],['08','PROEX financiamento']]),
    MEC_TOMADOR: lista([['00','desconhecido'],['01','nenhum'],['02','adm. pública e repr. internacional'],['03','aluguéis e arrend. mercantil de máquinas, equip., embarcações e aeronaves'],['04','arrend. mercantil de aeronave p/ transporte aéreo público'],['05','comissão a agentes externos na exportação'],['06','armazenagem, movimentação e transporte de carga no exterior'],['07','eventos FIFA (subsidiária)'],['08','eventos FIFA'],['09','fretes, arrendamentos de embarcações ou aeronaves e outros'],['10','material aeronáutico'],['11','promoção de bens no exterior'],['12','promoção de destinos turísticos brasileiros'],['13','promoção do Brasil no exterior'],['14','promoção de serviços no exterior'],['15','RECINE'],['16','RECOPA'],['17','registro e manutenção de marcas, patentes e cultivares'],['18','REICOMP'],['19','REIDI'],['20','REPENEC'],['21','REPES'],['22','RETAERO'],['23','RETID'],['24','royalties, assistência técnica, científica e assemelhados'],['25','avaliação da conformidade vinculada aos acordos da OMC'],['26','ZPE']]),
    MOV_BENS: lista([['0','desconhecido'],['1','não'],['2','vinculada à Declaração de Importação'],['3','vinculada à Declaração de Exportação']]),
    OBRA_OBRIGATORIA: ['070201','070202','070401','070501','070502','070601','070602','070701','070801','071701','071901','141403','141404'],
    obraObrigatoria(){ return this.OBRA_OBRIGATORIA.includes(this.p.servico.codigo_tributacao_nacional); },
    comObra: false, obraModo: 'endereco', obra: {inscricao_imobiliaria:'', codigo_obra:'', cib:'', endereco:{cep:'', logradouro:'', numero:'', complemento:'', bairro:''}},
    deducaoModo: 'nenhuma', docs: [],
    novoDoc(){ return {tipo_documento:'nfe', chave:'', municipio:'', numero:'', codigo_verificacao:'', modelo:'', serie:'', tipo_deducao:'2', descricao_outras:'', data_emissao:'', valor_dedutivel:'', valor_deducao:'', fornecedor_documento:'', fornecedor_nome:'', fornecedor_logradouro:'', fornecedor_numero:'', fornecedor_bairro:'', fornecedor_codigo_municipio:'', fornecedor_cep:''}; },
    novoReembolso(){ return {tipo_documento:'dfe', tipo_chave:'1', descricao_chave:'', chave:'', municipio:'', numero:'', descricao:'', fornecedor_documento:'', fornecedor_nome:'', data_emissao:'', data_competencia:'', tipo:'99', descricao_tipo:'', valor:''}; },
    hoje(){ return new Date().toISOString().slice(0,10); },
    subst: null, motivosSubst: [],
    ibscbs: null,
    lista: [], detalhe: null, filtroStatus: '', totalLista: null, limiteLista: 25, offsetLista: 0, carregandoLista:false, erroLista:'', _listaVersao:0, _consultaLista:null, xmlPrevia: '', previaId: '', previaPronta: false, previaPendencias: '', previaAvisos: [],
    ocupado: false, workerVivo: true, _timer: null,
    cls(s){ return MAPAS.emissao[s] || ''; },
    nomeEmpresa(id){ const e = this.empresas.find(x => x.id === id); return e ? e.razao_social : id; },
    fmtSubitem(c){ return (c||'').replace(/(\d{2})(\d{2})(\d{2})/,'$1.$2.$3'); },
    fmtNbs(c){ const d = (c||'').replace(/\D/g,''); return d.length === 9 ? d[0]+'.'+d.slice(1,5)+'.'+d.slice(5,7)+'.'+d.slice(7,9) : d; },
    rotuloTabela(nome, codigo){ const o = (this.tabelas[nome]||[]).find(x => x.codigo === codigo); return o ? o.codigo+' — '+o.descricao : (codigo || '—'); },
    async iniciar(){
      try { this.empresas = await api('/api/empresas'); } catch(e){ toast(e.message,'err'); }
      await this.carregarTabelas();
      await this.carregar();
      await this.iniciarRascunhos();
      await this.prepararSubstituicao();
      this._timer = setInterval(() => this.poll(), 3000);
    },
    async carregarTabelas(){ if (this.tabelas.ind_op.length) return;
      try { this.tabelas = await api('/api/emissao/ibscbs/tabelas'); } catch(e){ toast(e.message,'err'); } },

    // --- prestador (somente leitura, do cadastro) ------------------------------
    enderecoEmpresa(){ const e = this.empresa; if (!e || !e.logradouro) return 'endereço não cadastrado';
      return [e.logradouro, e.numero, e.complemento, e.bairro].filter(Boolean).join(', ') + ' · ' + [e.municipio, e.uf].filter(Boolean).join('/') + (e.cep ? ' · CEP '+e.cep : ''); },
    rotuloSimples(){ const r = this.empresa && this.empresa.regime; return {mei:'2 — optante, MEI', simples:'3 — optante, ME/EPP', presumido:'1 — não optante (lucro presumido)', real:'1 — não optante (lucro real)'}[r] || '—'; },
    rotuloApuracaoSN(){ const e = this.empresa; if (!e || !['mei','simples'].includes(e.regime)) return 'não se aplica';
      return {'1':'1 — IBS/CBS e ISS apurados pelo Simples', '2':'2 — ISS fora do Simples', '3':'3 — tributos federais e ISS fora do Simples'}[e.regime_apuracao_sn] || '1 — tudo pelo Simples (padrão)'; },

    // --- pessoas do cadastro → formulário ------------------------------------------
    aplicarPessoa(alvo, d){
      const t = pessoaVazia(); const f = pessoaFormulario(t, d.tomador);
      const comEnd = f.comEndereco && !!t.endereco.logradouro;
      if (alvo === 'tomador') { this.p.tomador = t; this.tomadorOnde = f.onde; this.comEndereco = comEnd; this.busca.origem = 'cadastro de empresas'; }
      else if (alvo === 'intermediario') { this.interm = t; this.intermOnde = f.onde; this.intermComEndereco = comEnd; }
      else if (alvo === 'destinatario' && this.ibscbs) { delete t.inscricao_municipal; this.ibscbs.destinatario = t; this.destOnde = f.onde; this.destComEndereco = comEnd; }
      toast((d.pessoa.nome || 'Pessoa') + ' carregado do cadastro'); },
    // --- tomador -----------------------------------------------------------------
    async buscarTomador(){
      const doc = (this.p.tomador.documento||'').replace(/\D/g,''); if (!doc || !this.empresaId) return;
      this.busca.ocupado = true; this.busca.origem = '';
      try { const r = await api('/api/consultas/tomador/'+doc+'?empresa_id='+this.empresaId);
        const t = pessoaVazia(); const f = pessoaFormulario(t, r.tomador);
        t.documento = doc; this.p.tomador = t; this.tomadorOnde = 'br';
        if (f.comEndereco && t.endereco.logradouro) this.comEndereco = true;
        this.busca.origem = {cadastro:'cadastro de empresas', historico:'histórico de emissões', nota:'nota indexada', cartao_cnpj:'cartão CNPJ'}[r.origem] || r.origem;
        toast('Tomador preenchido a partir de: '+this.busca.origem); }
      catch(e){ toast(e.message,'err'); }
      finally { this.busca.ocupado = false; } },

    // --- serviço, exportação, tributação, NBS ----------------------------------
    escolherServico(){ const s = (this.empresa ? this.empresa.servicos : []).find(x => String(x.id) === String(this.servicoId));
      this.p.servico.codigo_tributacao_nacional = s ? s.codigo_tributacao_nacional : '';
      this.p.servico.codigo_tributacao_municipal = s ? (s.codigo_tributacao_municipal || '') : '';
      this.aoTrocarServico(); },
    aoTrocarServico(){ this.sugerirIbscbs(); this.nbsBusca = ''; this.nbsSugestoes = []; if (this.p.servico.codigo_tributacao_nacional) this.buscarNbs();
      if (this.obraObrigatoria()) { this.comObra = true; if (this.comEndereco && !this.obra.endereco.cep) { const e = this.p.tomador.endereco; this.obra.endereco = {cep: e.cep||'', logradouro: e.logradouro||'', numero: e.numero||'', complemento: e.complemento||'', bairro: e.bairro||''}; } } else { this.comObra = false; } },
    // E0330: qualquer parte no exterior, prestação no exterior ou tributação 3 configura exportação
    exportacao(){ return this.p.tributacao_municipal.tributacao_issqn === '3' || !!this.p.servico.pais_prestacao
      || (this.comEndereco && this.tomadorOnde !== 'br') || (this.comIntermediario && this.intermComEndereco && this.intermOnde !== 'br'); },
    exigeNbs(){ return !!this.p.servico.pais_prestacao || (this.comEndereco && this.tomadorOnde !== 'br') || (this.comIntermediario && this.intermComEndereco && this.intermOnde !== 'br'); },
    semTributacao(){ return ['2','3','4'].includes(this.p.tributacao_municipal.tributacao_issqn); },
    aoTrocarTributacao(){ const tm = this.p.tributacao_municipal;
      if (this.semTributacao()) { tm.tipo_retencao_issqn = '1'; tm.aliquota = ''; tm.regime_especial = '0'; this.exig.ativa = 'nao'; this.bmAtivo = 'nao'; this.deducaoModo = 'nenhuma'; }
      if (tm.tributacao_issqn !== '3') tm.pais_resultado = '';
      if (this.ibscbs) { this.ibscbs.cst = ''; this.ibscbs.cclass_trib = ''; this.sugerirIbscbs(); } },
    construcaoCivil(){ return this.tabelas.subitens_construcao_sem_imovel.includes(this.p.servico.codigo_tributacao_nacional); },
    async buscarNbs(){ try { this.nbsSugestoes = await api('/api/consultas/nbs?limite=30&servico='+encodeURIComponent(this.p.servico.codigo_tributacao_nacional||'')+'&q='+encodeURIComponent(this.nbsBusca||'')); }
      catch(e){ this.nbsSugestoes = []; } },
    escolherNbs(codigo){ if (!codigo) return; const n = this.nbsSugestoes.find(x => x.codigo === codigo); if (!n) return;
      this.p.servico.nbs = n.codigo; this.nbsDescricao = n.descricao; },
    async descreverNbs(codigo){ this.nbsDescricao = ''; if (!codigo) return;
      try { const r = await api('/api/consultas/nbs?limite=1&q='+encodeURIComponent(codigo)); if (r.length && r[0].codigo === codigo) this.nbsDescricao = r[0].descricao; } catch(e){} },
    // estimativas: o SEFIN calcula os valores definitivos (vBC, vISSQN)
    deducaoTotal(){ if (this.semTributacao()) return 0; if (this.deducaoModo === 'valor') return dec(this.p.valores.deducao_valor);
      if (this.deducaoModo === 'documentos') return this.docs.reduce((s, d) => s + dec(d.valor_deducao), 0); return 0; },
    bcIssqn(){ if (this.semTributacao()) return 0;
      let bc = dec(this.p.valores.valor_servico) - dec(this.p.valores.desconto_incondicionado) - this.deducaoTotal();
      if (this.bmAtivo === 'sim') { if (this.bm.modo === 'valor') bc -= dec(this.bm.valor); else if (this.bm.modo === 'percentual') bc -= bc * dec(this.bm.percentual) / 100; }
      return Math.max(0, bc); },
    valorIssqn(){ return this.bcIssqn() * dec(this.p.tributacao_municipal.aliquota) / 100; },

    // --- IBS/CBS -------------------------------------------------------------
    ibscbsVazio(){ return {cind_op:'', cst:'', cclass_trib:'', ind_dest:'0', ind_final:'', destinatario: pessoaVazia(),
      compraGov: false, tipo_ente_governamental:'', tipo_operacao:'', nfse_referenciadas:'',
      imovelModo: 'endereco', imovel: {inscricao_imobiliaria:'', cib:'', endereco:{cep:'', logradouro:'', numero:'', complemento:'', bairro:''}}}; },
    classesDoCst(){ const cst = this.ibscbs ? this.ibscbs.cst : ''; return cst ? this.tabelas.classes.filter(c => c.cst === cst) : []; },
    indOpImovel(){ return !!this.ibscbs && this.tabelas.ind_op_imovel.includes(this.ibscbs.cind_op); },
    indOpExigeTomador(){ return !!this.ibscbs && this.tabelas.ind_op_exige_tomador.includes(this.ibscbs.cind_op); },
    // E0903: tpOper só em compra governamental ou nos subitens 25.05, 15.09, 17.12 e 10.05
    mostrarTpOper(){ return !!this.ibscbs && (this.ibscbs.compraGov || this.tabelas.subitens_tp_oper.includes((this.p.servico.codigo_tributacao_nacional||'').slice(0,4))); },
    aoTrocarIndOp(){ if (!this.ibscbs || !this.indOpImovel() || this.construcaoCivil() || !this.comObra) return;
      // imóvel (E0932) tem o mesmo desenho de endereço da obra: reaproveita se o imóvel ainda está vazio
      const im = this.ibscbs.imovel; if (im.cib || im.endereco.cep || im.endereco.logradouro) return;
      im.inscricao_imobiliaria = im.inscricao_imobiliaria || this.obra.inscricao_imobiliaria || '';
      if (this.obraModo === 'cib' && this.obra.cib) { this.ibscbs.imovelModo = 'cib'; im.cib = this.obra.cib; }
      else if (this.obraModo === 'endereco') { this.ibscbs.imovelModo = 'endereco'; im.endereco = {...this.obra.endereco}; } },
    async alternarIbscbs(ligado){
      if (!ligado) { this.ibscbs = null; this.reemb = []; return; }
      await this.carregarTabelas();
      this.ibscbs = this.ibscbsVazio(); this.destOnde = 'br'; this.destComEndereco = false;
      await this.sugerirIbscbs();
    },
    // CST e cClassTrib decorrem do tribISSQN/imunidade; cIndOp do subitem — só preenche o que está vazio
    async sugerirIbscbs(){ if (!this.ibscbs) return;
      const tm = this.p.tributacao_municipal;
      const q = new URLSearchParams({servico: this.p.servico.codigo_tributacao_nacional || '', tributacao_issqn: tm.tributacao_issqn || '1'});
      if (tm.tributacao_issqn === '2' && tm.tipo_imunidade) q.set('tipo_imunidade', tm.tipo_imunidade);
      try { const s = await api('/api/emissao/ibscbs/sugestao?' + q.toString());
        for (const k of ['cind_op','cst','cclass_trib']) if (s[k] && !this.ibscbs[k]) this.ibscbs[k] = s[k];
        this.aoTrocarIndOp();
      } catch(e){} },

    // chegou de "Substituir" na tela de notas: /emissao?substituir=<id da nota>
    async prepararSubstituicao(){
      const id = new URLSearchParams(location.search).get('substituir');
      if (!id) return;
      let nota;
      try { nota = await api('/api/nfse/' + id); } catch(e){ toast(e.message,'err'); return; }
      try { this.motivosSubst = (await api('/api/eventos-emissao/motivos')).substituicao; } catch(e){}
      this.empresaId = nota.empresa_id;
      await this.trocarEmpresa();
      // se a nota saiu daqui, o pedido original está gravado e vira o ponto de partida
      try {
        const pedidos = await api('/api/emissao?chave=' + nota.chave_acesso);
        if (pedidos.length && pedidos[0].payload) this.aplicarPedido(pedidos[0].payload);
        else toast('A nota original não foi emitida por aqui; preencha os dados à mão');
      } catch(e){ toast('Não foi possível reaproveitar os dados da nota original'); }
      this.subst = {chave_substituida: nota.chave_acesso,
                    motivo: (this.motivosSubst[0] || {}).codigo || '99',
                    descricao_motivo: '',
                    rotulo: 'NFS-e nº ' + nota.numero + ' · ' + fmtData(nota.data_emissao)};
    },
    async trocarEmpresa(){
      this.empresa = this.empresas.find(e => e.id == this.empresaId) || null;
      this.servicoId = ''; this.p.servico.codigo_tributacao_nacional = ''; this.p.servico.codigo_tributacao_municipal = '';
      this.p.tributacao_municipal.regime_especial = (this.empresa && this.empresa.regime_especial) || '0';
      if (this.empresa) { try { this.seq = await api('/api/emissao/sequencial/'+this.empresa.id); } catch(e){} }
    },
    limpar(){ this.limparConferencia(); this.p = vazio(); this.p.tributacao_municipal.regime_especial = (this.empresa && this.empresa.regime_especial) || '0';
      this.subst=null; this.destOnde='br'; this.destComEndereco=false; this.obraModo='endereco';
      this.obra={inscricao_imobiliaria:'',codigo_obra:'',cib:'',endereco:{cep:'',logradouro:'',numero:'',complemento:'',bairro:''}};
      this.comEndereco = false; this.tomadorOnde = 'br'; this.busca = {ocupado: false, origem: ''};
      this.comIntermediario = false; this.interm = pessoaVazia(); this.intermOnde = 'br'; this.intermComEndereco = false;
      this.servicoId = ''; this.comObra = false; this.deducaoModo = 'nenhuma'; this.docs = []; this.comExt = comExtVazio();
      this.exig = {ativa: 'nao', tipo: '1', processo: ''}; this.bmAtivo = 'nao'; this.bm = {numero: '', modo: '', valor: '', percentual: ''};
      this.nbsBusca = ''; this.nbsSugestoes = []; this.nbsDescricao = ''; this.ibscbs = null; this.reemb = []; this.xmlPrevia=''; },

    prepararFormularioRascunho(conteudo){
      const padrao={p:vazio(),comEndereco:false,tomadorOnde:'br',comIntermediario:false,interm:pessoaVazia(),intermOnde:'br',intermComEndereco:false,destOnde:'br',destComEndereco:false,servicoId:'',comExt:comExtVazio(),exig:{ativa:'nao',tipo:'1',processo:''},bmAtivo:'nao',bm:{numero:'',modo:'',valor:'',percentual:''},reemb:[],comObra:false,obraModo:'endereco',obra:{inscricao_imobiliaria:'',codigo_obra:'',cib:'',endereco:{cep:'',logradouro:'',numero:'',complemento:'',bairro:''}},deducaoModo:'nenhuma',docs:[],subst:null,ibscbs:null};
      const c={...conteudo};
      for(const k of ['subst','ibscbs']) if(c[k]){
        c[k]=restaurarCamposRascunho(k==='ibscbs' ? this.ibscbsVazio() : {chave_substituida:'',motivo:'',descricao_motivo:'',rotulo:''},c[k]);
        padrao[k]=c[k];
      }
      const estado=restaurarCamposRascunho(padrao,c);
      estado.docs=estado.docs.map(d=>restaurarCamposRascunho(this.novoDoc(),d));
      estado.reemb=estado.reemb.map(r=>restaurarCamposRascunho(this.novoReembolso(),r));
      // x-moeda trabalha com Number; rascunhos parciais podem trazer texto pt-BR.
      const numero=v=>{
        if(v==='' || v===null) return '';
        const texto=String(v).trim();
        const local=/^-?(?:\d+|\d{1,3}(?:\.\d{3})+),\d+$/.test(texto);
        const normal=local ? texto.replace(/\./g,'').replace(',','.') : texto;
        if(!/^-?\d+(?:\.\d+)?$/.test(normal) || !Number.isFinite(Number(normal))) throw Error('Valor numérico incompatível no rascunho.');
        return Number(normal);
      };
      const ajustar=(obj,chaves)=>{for(const k of chaves) obj[k]=numero(obj[k]);};
      ajustar(estado.p.valores,Object.keys(estado.p.valores));
      ajustar(estado.p.tributacao_municipal,['aliquota']);
      ajustar(estado.p.tributacao_federal,['retencao_irrf','retencao_csll','retencao_inss']);
      ajustar(estado.p.tributacao_federal.pis_cofins,['base_calculo','aliquota_pis','aliquota_cofins','valor_pis','valor_cofins']);
      ajustar(estado.p.total_tributos,['percentual_sn','federal','estadual','municipal']);
      ajustar(estado.comExt,['valor_moeda']);ajustar(estado.bm,['valor','percentual']);
      for(const d of estado.docs) ajustar(d,['valor_dedutivel','valor_deducao']);
      for(const r of estado.reemb) ajustar(r,['valor']);
      return estado;
    },

    // --- duplicar: o inverso de corpo() -----------------------------------
    // corpo() achata o formulário em payload e apaga o que está vazio; aqui o
    // payload volta a ser formulário. Os estados que a tela deriva e que não
    // existem no payload (onde está cada pessoa, se tem endereço, obra, modo de
    // dedução, sim/não da suspensão e do benefício) são reconstruídos.
    aplicarPedido(origem){
      const o = JSON.parse(JSON.stringify(origem));
      const p = vazio();

      const t = pessoaFormulario(p.tomador, o.tomador || null);
      this.tomadorOnde = t.onde; this.comEndereco = t.comEndereco; this.busca = {ocupado: false, origem: ''};

      this.comIntermediario = !!o.intermediario; this.interm = pessoaVazia();
      const im = pessoaFormulario(this.interm, o.intermediario || null);
      this.intermOnde = im.onde; this.intermComEndereco = im.comEndereco;

      copiar(p.servico, o.servico);
      p.servico.itens_pedido = ((o.servico || {}).itens_pedido || []).join(', ');
      const svc = (this.empresa ? this.empresa.servicos : []).find(s => s.codigo_tributacao_nacional === p.servico.codigo_tributacao_nacional);
      this.servicoId = svc ? String(svc.id) : '';
      this.descreverNbs(p.servico.nbs);
      this.comExt = comExtVazio(); copiar(this.comExt, (o.servico || {}).comercio_exterior);
      const obra = (o.servico || {}).obra || null;
      this.comObra = !!obra;
      this.obraModo = obra ? (obra.codigo_obra ? 'codigo_obra' : (obra.cib ? 'cib' : 'endereco')) : 'endereco';
      this.obra = {inscricao_imobiliaria:'', codigo_obra:'', cib:'', endereco:{cep:'', logradouro:'', numero:'', complemento:'', bairro:''}};
      copiar(this.obra, obra);
      copiar(this.obra.endereco, obra && obra.endereco);

      copiar(p.valores, o.valores);
      const docs = (o.valores || {}).deducao_documentos || null;
      this.deducaoModo = docs ? 'documentos'
                       : (((o.valores || {}).deducao_valor != null) ? 'valor' : 'nenhuma');
      this.docs = (docs || []).map(d => { const x = this.novoDoc(); copiar(x, d);
        const f = d.fornecedor || {}, fe = f.endereco || {};
        x.fornecedor_documento = f.documento || ''; x.fornecedor_nome = f.nome || '';
        x.fornecedor_logradouro = fe.logradouro || ''; x.fornecedor_numero = fe.numero || '';
        x.fornecedor_bairro = fe.bairro || ''; x.fornecedor_codigo_municipio = fe.codigo_municipio || '';
        x.fornecedor_cep = fe.cep || '';
        return x; });

      const tm = o.tributacao_municipal || {};
      copiar(p.tributacao_municipal, tm);
      if (!tm.regime_especial) p.tributacao_municipal.regime_especial = (this.empresa && this.empresa.regime_especial) || '0';
      const ex = tm.exigibilidade_suspensa || null;
      this.exig = {ativa: ex ? 'sim' : 'nao', tipo: (ex && ex.tipo) || '1', processo: ex ? String(ex.processo || '').replace(/^0+/, '') : ''};
      const bm = tm.beneficio_municipal || null;
      this.bmAtivo = bm ? 'sim' : 'nao';
      this.bm = {numero: (bm && bm.numero) || '', modo: bm ? (bm.reducao_valor != null ? 'valor' : (bm.reducao_percentual != null ? 'percentual' : '')) : '',
                 valor: (bm && bm.reducao_valor) || '', percentual: (bm && bm.reducao_percentual) || ''};
      const tf = o.tributacao_federal || {};
      copiar(p.tributacao_federal, tf);
      copiar(p.tributacao_federal.pis_cofins, tf.pis_cofins);
      copiar(p.total_tributos, o.total_tributos);

      // não se copia: a nota é nova. Competência volta ao padrão (data da
      // emissão), e referência externa identifica UM pedido, não dois.
      p.competencia = ''; p.referencia_externa = '';
      this.ibscbs = null; this.reemb = []; this.destOnde = 'br'; this.destComEndereco = false;
      if (o.ibscbs) {
        const ib = this.ibscbsVazio();
        copiar(ib, o.ibscbs);
        ib.ind_final = o.ibscbs.ind_final == null ? '' : String(o.ibscbs.ind_final);
        const d = pessoaFormulario(ib.destinatario, o.ibscbs.destinatario || null);
        this.destOnde = d.onde; this.destComEndereco = d.comEndereco;
        ib.compraGov = !!o.ibscbs.tipo_ente_governamental;
        ib.nfse_referenciadas = (o.ibscbs.nfse_referenciadas || []).join(', ');
        const imv = o.ibscbs.imovel || null;
        ib.imovelModo = imv && imv.cib ? 'cib' : 'endereco';
        copiar(ib.imovel, imv); copiar(ib.imovel.endereco, imv && imv.endereco);
        this.reemb = (o.ibscbs.reembolsos || []).map(r => { const x = this.novoReembolso(); copiar(x, r);
          x.fornecedor_documento = (r.fornecedor || {}).documento || ''; x.fornecedor_nome = (r.fornecedor || {}).nome || ''; return x; });
        this.ibscbs = ib;
        this.carregarTabelas();
      }
      this.p = p;
      this.xmlPrevia = ''; this.previaId = ''; this.previaPronta = false;
      this.previaPendencias = ''; this.previaAvisos = [];
    },
    async duplicar(sol){
      if(this.ocupadoFormulario || !(await this.confirmarDescarte())) return;
      if (!sol || !sol.payload) { toast('Esta solicitação não guardou os dados do pedido', 'err'); return; }
      if (sol.status === 'autorizada' && !(await confirmar({
            titulo: 'Duplicar uma nota autorizada?',
            texto: 'A #'+sol.id+' já virou NFS-e. Duplicar não copia aquela nota: prepara um pedido novo, '
                 + 'que vai gerar outra NFS-e, com numeração e valor fiscal próprios.',
            rotuloOk: 'Preparar novo pedido'}))) return;
      this.desvincularRascunho(); this.limpar();
      if (this.empresaId != sol.empresa_id) { this.empresaId = sol.empresa_id; await this.trocarEmpresa(); }
      this.aplicarPedido(sol.payload);
      this.detalhe = null;
      toast('Dados copiados da #'+sol.id+' · confira antes de emitir');
      window.scrollTo({top: 0, behavior: 'smooth'});
    },
    corpo(){
      const p = JSON.parse(JSON.stringify(this.p));
      p.tomador = pessoaPayload(this.p.tomador, this.tomadorOnde, this.comEndereco);
      if (this.comIntermediario) { const im = pessoaPayload(this.interm, this.intermOnde, this.intermComEndereco); if (im) p.intermediario = im; }
      for (const k of Object.keys(p.servico)) if (p.servico[k] === '') delete p.servico[k];
      if (!p.servico.numero_pedido) delete p.servico.itens_pedido;
      if (this.comObra) {
        const o = {}; if (this.obra.inscricao_imobiliaria) o.inscricao_imobiliaria = this.obra.inscricao_imobiliaria;
        if (this.obraModo === 'codigo_obra') o.codigo_obra = this.obra.codigo_obra;
        else if (this.obraModo === 'cib') o.cib = this.obra.cib;
        else { o.endereco = {...this.obra.endereco}; if (!o.endereco.complemento) delete o.endereco.complemento; }
        p.servico.obra = o;
      }
      if (this.exportacao()) {
        const c = {...this.comExt}; for (const k of Object.keys(c)) if (c[k] === '') delete c[k];
        if (c.valor_moeda !== undefined) c.valor_moeda = String(c.valor_moeda);
        p.servico.comercio_exterior = c;
      }
      for (const k of Object.keys(p.valores)) { const v = num(p.valores[k]); if (v === undefined) delete p.valores[k]; else p.valores[k] = v; }
      if (!this.comIntermediario) delete p.valores.valor_recebido;
      if (this.deducaoModo !== 'valor') delete p.valores.deducao_valor;
      if (this.deducaoModo === 'documentos') {
        p.valores.deducao_documentos = this.docs.map(d => { const x = {...d};
          for (const k of Object.keys(x)) if (x[k] === '') delete x[k];
          if (x.fornecedor_documento) { x.fornecedor = {documento: x.fornecedor_documento, nome: x.fornecedor_nome || ''};
            if (x.fornecedor_logradouro || x.fornecedor_cep) x.fornecedor.endereco = {logradouro: x.fornecedor_logradouro||'', numero: x.fornecedor_numero||'', bairro: x.fornecedor_bairro||'', codigo_municipio: x.fornecedor_codigo_municipio||'', cep: x.fornecedor_cep||''}; }
          for (const k of ['fornecedor_documento','fornecedor_nome','fornecedor_logradouro','fornecedor_numero','fornecedor_bairro','fornecedor_codigo_municipio','fornecedor_cep']) delete x[k];
          for (const k of ['valor_dedutivel','valor_deducao']) if (x[k] !== undefined) x[k] = String(x[k]);
          return x; });
      }
      const tm = p.tributacao_municipal; tm.aliquota = num(tm.aliquota); if (tm.aliquota === undefined) delete tm.aliquota;
      if (tm.tributacao_issqn !== '2') delete tm.tipo_imunidade;
      if (tm.tributacao_issqn !== '3' || !tm.pais_resultado) delete tm.pais_resultado;
      if (!tm.regime_especial) delete tm.regime_especial;
      if (this.exig.ativa === 'sim') tm.exigibilidade_suspensa = {tipo: this.exig.tipo, processo: this.exig.processo};
      if (this.bmAtivo === 'sim' && this.bm.numero) { tm.beneficio_municipal = {numero: this.bm.numero};
        if (this.bm.modo === 'valor' && num(this.bm.valor) !== undefined) tm.beneficio_municipal.reducao_valor = String(this.bm.valor);
        if (this.bm.modo === 'percentual' && num(this.bm.percentual) !== undefined) tm.beneficio_municipal.reducao_percentual = String(this.bm.percentual); }
      const tf = p.tributacao_federal;
      for (const k of ['retencao_irrf','retencao_csll','retencao_inss']) { const v = num(tf[k]); if (v === undefined) delete tf[k]; else tf[k] = v; }
      for (const k of ['base_calculo','aliquota_pis','aliquota_cofins','valor_pis','valor_cofins']) { const v = num(tf.pis_cofins[k]); if (v === undefined) delete tf.pis_cofins[k]; else tf.pis_cofins[k] = v; }
      const tt = p.total_tributos; for (const k of ['percentual_sn','federal','estadual','municipal']) { const v = num(tt[k]); if (v === undefined) delete tt[k]; else tt[k] = v; }
      if (!p.competencia) delete p.competencia;
      if (!p.referencia_externa) delete p.referencia_externa;
      if (this.ibscbs) {
        const ib = {cind_op: this.ibscbs.cind_op, cst: this.ibscbs.cst, cclass_trib: this.ibscbs.cclass_trib, ind_dest: this.ibscbs.ind_dest || '0'};
        if (this.ibscbs.ind_final !== '') ib.ind_final = this.ibscbs.ind_final;
        if (ib.ind_dest === '1') { const d = pessoaPayload(this.ibscbs.destinatario, this.destOnde, this.destComEndereco);
          if (d) { delete d.inscricao_municipal; ib.destinatario = d; } }
        if (this.ibscbs.compraGov && this.ibscbs.tipo_ente_governamental) ib.tipo_ente_governamental = this.ibscbs.tipo_ente_governamental;
        if (this.mostrarTpOper() && this.ibscbs.tipo_operacao) { ib.tipo_operacao = this.ibscbs.tipo_operacao;
          if (['2','3'].includes(ib.tipo_operacao) && this.ibscbs.nfse_referenciadas.trim()) ib.nfse_referenciadas = this.ibscbs.nfse_referenciadas; }
        if (this.indOpImovel() && !this.construcaoCivil()) { const im = this.ibscbs.imovel, o = {};
          if (im.inscricao_imobiliaria) o.inscricao_imobiliaria = im.inscricao_imobiliaria;
          if (this.ibscbs.imovelModo === 'cib') o.cib = im.cib;
          else { o.endereco = {...im.endereco}; if (!o.endereco.complemento) delete o.endereco.complemento; }
          ib.imovel = o; }
        if (this.reemb.length) ib.reembolsos = this.reemb.map(r => { const x = {...r};
          for (const k of Object.keys(x)) if (x[k] === '') delete x[k];
          if (x.fornecedor_documento) x.fornecedor = {documento: x.fornecedor_documento, nome: x.fornecedor_nome || ''};
          delete x.fornecedor_documento; delete x.fornecedor_nome;
          if (x.tipo_documento !== 'dfe') { delete x.tipo_chave; delete x.chave; delete x.descricao_chave; }
          if (x.valor !== undefined) x.valor = String(x.valor);
          return x; });
        p.ibscbs = ib;
      }
      if (this.subst) {
        p.substituicao = {chave_substituida: this.subst.chave_substituida, motivo: this.subst.motivo};
        if (this.subst.descricao_motivo) p.substituicao.descricao_motivo = this.subst.descricao_motivo;
      }
      return p;
    },
    async previa(){
      if(this.ocupadoFormulario || this.encaminhadoId) return;
      if(!this.conferirAntesDaAcao()) return;
      this.ocupado = true;
      const assinatura=this.assinaturaFormulario();
      try { const r = await api('/api/emissao/'+this.empresaId+'/previa', {method:'POST', body:this.corpo()});
            if(assinatura!==this.assinaturaFormulario()) return;
            this.xmlPrevia = r.xml; this.previaId = r.id_dps; this.previaPronta = r.pronta_para_emitir; this.previaPendencias = r.pendencias || ''; this.previaAvisos = r.avisos || []; }
      catch(e){ if(assinatura===this.assinaturaFormulario()) this.erroAcaoEmissao(e); }
      finally { this.ocupado = false; }
    },
    async emitir(){
      if (!this.empresa || this.ocupadoFormulario || this.encaminhadoId) return;
      if(!this.conferirAntesDaAcao()) return;
      this.ocupado = true;
      try {
        if (this.empresa.ambiente_emissao === 'producao' && !this.empresa.emissao_simulada && !(await confirmar({titulo:'Emitir NFS-e real?', texto:'Esta empresa está em PRODUÇÃO: a nota terá valor fiscal e só pode ser desfeita por cancelamento.', perigoso:true, rotuloOk:'Emitir'}))) return;
        const deRascunho=!!this.rascunhoId;
        if(deRascunho && this.alterado && !(await this.persistirRascunho())) return;
        if(deRascunho && this.alterado){this.erroRascunho='O formulário mudou durante o salvamento. Revise antes de emitir.';return;}
        const r=await api(deRascunho ? '/api/rascunhos-emissao/'+this.rascunhoId+'/emitir' : '/api/emissao/'+this.empresaId,{method:'POST',body:deRascunho ? {revisao:this.revisaoRascunho,pedido:this.corpo()} : this.corpo()});
        this.encaminhadoId=r.id; this._baseRascunho=this.assinaturaFormulario();
        toast('Solicitação #'+r.id+' na fila'); this.xmlPrevia=''; await this.carregar(); await this.buscarRascunhos(false);
      }
      catch(e){ this.erroAcaoEmissao(e); }
      finally { this.ocupado = false; }
    },
    irLista(offset,limite){
      if (offset === 0 && this.filtroStatus !== (this._consultaLista?.filtros.status || '')) return this.carregar(true);
      return mudarPaginaListagem(this,offset,limite,this.$refs.listagem);
    },
    async carregar(novoFiltro=false){
      const filtros = novoFiltro ? (this.filtroStatus ? {status:this.filtroStatus} : {}) : (this._consultaLista?.filtros || {});
      await consultarListagem(this,'/api/emissao','itens',filtros,novoFiltro ? 0 : this.offsetLista,this.limiteLista,{total:'totalLista',offset:'offsetLista',limite:'limiteLista'});
      try { this.workerVivo = (await api('/api/status')).saude.worker_vivo; } catch(e){}
      if (this.empresa) { try { this.seq = await api('/api/emissao/sequencial/'+this.empresa.id); } catch(e){} }
    },
    async poll(){
      if (!this.lista.some(s => s.ativa)) return;
      const antes = this.lista.filter(s => s.ativa).map(s => s.id);
      await this.carregar();
      for (const id of antes) { const s = this.lista.find(x => x.id === id); if (s && !s.ativa) toast('#'+s.id+' → '+s.status, ['autorizada','simulada'].includes(s.status) ? 'ok' : 'err'); if (this.detalhe && this.detalhe.id === id) this.abrir(id); }
    },
    async abrir(id){ try { this.detalhe = await api('/api/emissao/'+id); } catch(e){ toast(e.message,'err'); } },
    async reprocessar(id){ try { await api('/api/emissao/'+id+'/reprocessar', {method:'POST'}); toast('#'+id+' de volta à fila'); await this.carregar(); } catch(e){ toast(e.message,'err'); } },
    destroy(){clearInterval(this._timer);this.limparConferencia();this.destruirRascunhos();},
  };
}
