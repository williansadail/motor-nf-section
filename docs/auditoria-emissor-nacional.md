# Auditoria do formulário de emissão contra o Emissor Nacional (20/09/2026)

Escopo: os campos do módulo Emissor (tela `web/templates/emissao.html`, contrato
`emissor/payload.py`, montagem `fiscal/dps.py`, regras `fiscal/regras.py`, guardas
`emissor/fila.py`, tabelas `fiscal/ibscbs.py`) contra as regras oficiais de preenchimento da
DPS, incluindo IBS/CBS (LC 214/2025).

## Estado após a implementação (20/09/2026)

Tudo o que a auditoria apontou como implementável foi feito no mesmo dia (commit "Conformidade
com o Emissor Nacional"). Resumo do que mudou; o corpo do relatório abaixo descreve o estado
**anterior**, para registro.

| Item | Situação |
|---|---|
| Intermediário completo na tela (endereço Brasil/exterior, NIF/cNaoNIF, IM, fone, e-mail) | feito |
| Destinatário no exterior (NIF/cNaoNIF, endereço dual, complemento) | feito |
| `cNaoNIF` = 0 recusado (E0226/E0286) | feito (payload e tela) |
| Compras governamentais: `tpEnteGov`, `tpOper` (E0903/E0904), `gRefNFSe` (E0905/E0906) | feito |
| `IBSCBS/imovel` (E0931/E0932), reaproveitando a obra | feito |
| `serv/comExt` completo (E0330) e país do resultado na tela | feito |
| NBS: tabela do Anexo VIII (`fiscal/nbs.py`), busca na tela, E0316 (aviso) / E0318 (bloqueio) | feito |
| `xPed` / `gItemPed` | feito |
| E0580 / E0602 / E0585 (sem retenção, alíquota, suspensão com tribISSQN 2/3/4) | feito (regras + tela) |
| E0223 / E0281 (exterior ⇒ NIF), E0264 / E0293 (retenção pelo intermediário) | feito |
| E0187 / E0234 por `cIndOp` | feito |
| E0900 (IBS/CBS obrigatório por competência) | **aviso**, não bloqueio — o SEFIN ainda aceita |
| E0061 (substituição por MEI/ME-EPP) | feito na fila |
| `xNome` ≤ 150 | mantido 300: o XSD 1.01 (`TSNomeRazaoSocial`) permite 300 para tomador/intermediário; 150 só no destinatário |
| `CAEPF`, `gReeRepRes`, `cCredPres`, `gTribRegular`, `gDif` | não feitos (sem regra ativa / sem classe que exija) |
| `adq`, `tpNFCredito`, `tpNFDebito` | não existem no XSD 1.01 embarcado |
| Aceitação pelo SEFIN dos grupos novos | **não exercitada** (sem produção restrita) |

## Ajustes de layout (21/09/2026)

Segunda rodada, a partir do documento "Emissão de NFS-e — ajustes de layout" (avaliado item a
item contra o XSD 1.01, as NT 007/009 e os Anexos VI v1.04 / VII v1.02, baixados do portal):

| Item do documento | Avaliação | Situação |
|---|---|---|
| 0 — IBS/CBS sim/não; compra governamental sim/não | Plausível; `tpEnteGov` vive no grupo IBSCBS, então a pergunta só aparece com IBS/CBS = Sim (resolve o "ponto a confirmar 1": um lugar só, no topo) | feito |
| 1 — Prestador somente leitura (endereço, Simples, apuração SN) | Plausível | feito (mais regime especial e IM) |
| 2 — Busca do tomador na base, cadastro na emissão | Plausível. Primeiro resolvido pelo histórico; em 21/09/2026 ganhou a tabela `pessoas` (cadastro por empresa com papéis, alimentado ao emitir e importável do histórico), que passou a ser o primeiro nível de `/api/consultas/tomador` | feito |
| 2 — destinatário é o próprio adquirente? | Plausível (E0910) | feito, no passo 2 |
| 3 — Serviço pré-cadastrado preenche cTribNac e cTribMun | Plausível | feito |
| 3 — NBS e cIndOp por seleção | Plausível; tabelas levantadas: NBS do Anexo VIII, cIndOp do Anexo VII **v1.02** (39 códigos, não 26) | feito |
| 4 — Valor recebido pelo intermediário | Plausível: é `vReceb` do XSD ("valor recebido pelo intermediário"); mostrado quando há intermediário, aviso sem ele | feito |
| 4.1 — Tributação municipal (tributação, regime especial, suspensão, retenção, benefício, dedução, alíquota, BC, ISSQN) | Plausível. Regime especial: o XSD tem 8 opções (não só "Nenhum/Sociedade de profissionais"); por nota, padrão do cadastro. BC e ISSQN são **estimativas** (o SEFIN calcula). Dedução "depende do município": não há fonte de parâmetros municipais — fica a orientação e a validação do SEFIN (E0449) | feito |
| 4.2 — PIS/COFINS 34 CST, retenção 8 códigos, IRRF, contribuições sociais retidas, previdenciária | Plausível e confirmado pela NT 007 (em produção desde 09/02/2026): retenções de PIS/COFINS/CSLL somadas em `vRetCSLL`; `vPis`/`vCofins` são débito próprio | feito |
| 4.3 — CST (Tabela C, 18) e cClassTrib (Tabela D, 161) filtrada pelo CST | **Correção importante**: a tabela que o app usava (aba "Associação" do Anexo VI v1.01.03) era um rascunho; a Tabela D é a nacional, coerente com o Anexo VIII e com a RN. Substituída; derivações refeitas (exportação → 410027, imunidades → 410005–410009) | feito |
| 4.3 — Documentos referenciados (reembolso, repasse, ressarcimento) | Plausível: `gReeRepRes` do XSD 1.01, com as regras E0940–E0953 | feito |
| Ponto 2 (bloco 4.3 só com IBS/CBS = Sim) | Sim | feito |
| Ponto 4 (dedução por município) | Sem fonte oficial de parâmetros; mantida a validação do SEFIN | não feito |
| Ponto 5 (descrições repetidas 200006/200012, 221002/221003) | Mantidas como no original | — |

Descobertas laterais: a NT 009 (04/06/2026) descreve um leiaute futuro (46 campos fora do XSD
1.01) sem cronograma — não implementado; E0931/E0932 mudaram de sentido na RN v1.04 e foram
corrigidas; E0900 não existe mais na v1.04.

## Fontes usadas e o que NÃO foi consultado

| Fonte | Versão | Onde está |
|---|---|---|
| XSD oficial da DPS/NFS-e 1.01 | 1.01 | `plataforma/fiscal/xsd/1.01/` |
| Anexo VI — **Leiaute e Regras de Negócio DPS/NFS-e – RTC (IBS/CBS)** | v1.01.03, NT 004 | `docs/oficial/anexovi-leiautesrn_rtc_ibscbs-v1-01-03-nt004.xlsx` |
| Anexo VII — códigos indicadores de operação (`cIndOp`) | v1.00 | `docs/oficial/anexovii-indop_ibscbs_v1-00-00.xlsx` |
| Anexo VIII — correlação item LC 116 × NBS × cIndOp × cClassTrib | v1.01 (**em desenvolvimento**) | `docs/oficial/anexoviii-…xlsx` |
| NT 008/2026 (DANFSe) | v1.02 | `docs/oficial/nt-008-…pdf` |
| ANEXO I (regras de negócio pré-RTC) | 09/02/2026 | já cruzado em `fiscal/regras.py` (ver `achados-leiaute.md`) |
| Comportamento real do SEFIN | 20/09/2026 | duas NFS-e autorizadas em produção **sem** o grupo IBS/CBS |

A aba "RN DPS_NFS-e – RTC_IBSCBS" do Anexo VI é a lista de regras que o SEFIN aplica ao receber a
DPS, com código de erro e efeito. É ela, e não a interface do portal, que decide rejeição. **Não foi
consultado**: o Manual de Orientação do Contribuinte em PDF nem a interface viva do Emissor Nacional.
Os textos de tela citados na demanda (tooltips, "Onde está localizado o estabelecimento?") são a
descrição do solicitante e estão marcados como *não verificados* — a conformidade que importa para
o ADN é a do XML, não a do rótulo.

## 1. Tabela campo a campo

Legenda: **existe** = o dado chega ao XML pelo app; **rótulo** = texto/opções da tela batem com o
oficial; **condicional** = a obrigatoriedade condicional está implementada (tela **e** backend).

### Etapa "Pessoas" — informações gerais e IBS/CBS

| Campo oficial (XML) | Existe | Rótulo/opções | Condicional | Observação / gap |
|---|---|---|---|---|
| "Preencher IBS/CBS?" → grupo `IBSCBS` | Sim (caixa "Informar IBS/CBS nesta nota", passo 8) | Não literal | **Não** | RN **E0900: "Obrigatório a partir da data de competência 05/01/2026"**. O app trata como opcional, desligado por padrão. Porém o SEFIN autorizou em 20/09/2026 duas notas sem o grupo (nº 3 e 4 da MASA), então a regra **não está sendo aplicada em produção** — coerente com a nota de que a exigência vale só após o regulamento. Gap: sem aviso ao operador e sem chave para tornar o grupo padrão. |
| `IBSCBS/finNFSe` | Sim (fixo `0`) | n/a | Sim | Único valor admitido (`TSRTCFinNFSe`). |
| Compras governamentais: `IBSCBS/tpEnteGov` (+ `xTpEnteGov`) | **Não** | — | — | Opções oficiais `TSRTCTpEnteGov`: 1 União, 2 Estado, 3 Distrito Federal, 4 Município — batem com a lista da demanda. Efeitos em cascata: E0903 (`tpOper` obrigatório), E1522/E1523 (`pRedutor` na NFS-e), E1600/E1601 (`gTribCompraGov`). |
| `IBSCBS/tpOper` (tipo de operação) | **Não** | — | — | Ver item 7. |
| `IBSCBS/gRefNFSe/refNFSe` | **Não** | — | — | E0905/E0906: obrigatório quando `tpOper` = 2 ou 3, proibido nos demais. |
| `IBSCBS/indFinal` (uso ou consumo pessoal, art. 57) | Sim | "Uso ou consumo pessoal (art. 57)" · não/sim | Sim (opcional) | OK. |
| `IBSCBS/tpNFCredito`, `tpNFDebito`, `adq` | **Não** | — | — | Existem no leiaute RTC v1.01.03 (`adq` = adquirente, mesmo desenho de `dest`). Sem regra de negócio localizada na RN; baixa prioridade até haver caso de uso. |
| "Tomador obrigatoriamente no Brasil quando IBS/CBS" | — | — | **Não localizada** | Não há regra com esse enunciado na RN oficial. O que existe: **E0187** (para `cIndOp` 030102, 050102, 100101, 100301, 100501, 030103, 050103, 100102, 100201, 100302, 100401, 100502, 100601 o grupo `toma` é obrigatório) e **E0234** (para esses mesmos `cIndOp`, ou subitens com incidência no tomador, o **endereço** do tomador é obrigatório). O app não implementa nenhuma das duas. *Não verificado* se o portal força "Brasil" na interface. |

### Etapa "Pessoas" — destinatário

| Campo oficial (XML) | Existe | Rótulo/opções | Condicional | Observação / gap |
|---|---|---|---|---|
| `IBSCBS/indDest` ("o destinatário é o próprio adquirente?") | Sim | "Destinatário: é o próprio tomador / é outro" — mesma semântica, texto diferente | Sim | E0910 ("`dest` só quando `indDest`=1") implementada no backend (`IbsCbs._dest` descarta o destinatário quando 0). |
| Tooltip com o conceito tomador/adquirente × destinatário | Não | — | — | *Não verificado* no portal. Fácil de acrescentar (`.ajuda`). |
| `IBSCBS/dest` — CNPJ/CPF/NIF/cNaoNIF, nome, fone, e-mail | Sim | — | Parcial | Backend usa o modelo `Tomador` (aceita NIF e `cNaoNIF`); a **tela só oferece CNPJ/CPF**. |
| `IBSCBS/dest/end` — Brasil (`endNac`) | Sim | — | Sim | Tela: logradouro, número, bairro, IBGE, CEP. Falta **complemento** na tela (o backend aceita). |
| `IBSCBS/dest/end` — Exterior (`endExt`: país, código postal, cidade, estado/província) | **Não na tela** | — | — | O backend (`Endereco` com `pais`) já monta `endExt`; a tela do destinatário não tem o layout dual. Gap médio. |
| `IBSCBS/dest` sem `IM` | Sim | n/a | Sim | `TCRTCInfoDest` não tem IM; a montagem usa `_pessoa(..., com_im=False)`. |

### Etapa "Pessoas" — intermediário

| Campo oficial (XML) | Existe | Rótulo/opções | Condicional | Observação / gap |
|---|---|---|---|---|
| `interm` — CNPJ/CPF, nome | Sim (passo 2) | "Há intermediário na operação" | — | OK. |
| `interm/NIF` + "O NIF será informado?" (`cNaoNIF`) | **Não na tela** | — | — | Backend (`Tomador`) aceita `nif` (máx. 40, sem máscara — correto, varia por país) e `motivo_sem_nif`; a tela do intermediário **só tem CNPJ/CPF e nome**. RN: **E0281** (endereço no exterior exige NIF ou cNaoNIF), **E0286** (cNaoNIF=0 é rejeição), **E0292** (NIF exige xNome). |
| `interm/end` dual Brasil/Exterior | **Não na tela** | — | — | RN: **E1388** (intermediário por CNPJ exige `endNac` — já em `regras.py`), **E0293** (retenção pelo intermediário, `tpRetISSQN`=3, exige `endNac`), **E0264** (`tpRetISSQN`=3 exige intermediário por CNPJ/CPF), **E0299** (país ≠ BR). Gap alto: hoje é impossível emitir com intermediário sem cair em E1388. |
| `interm/IM`, `fone`, `email` | **Não na tela** | — | — | Backend aceita. **E0300** valida estrutura do e-mail. |

### Etapa "Serviço"

| Campo oficial (XML) | Existe | Rótulo/opções | Condicional | Observação / gap |
|---|---|---|---|---|
| "Imunidade / exportação / não incidência?" → `tribISSQN` | Sim | Combo direto com as 4 opções do XSD ("1 — operação tributável", "2 — imunidade", "3 — exportação de serviço", "4 — não incidência"). O portal usa Sim/Não + qualificador; o **dado** é o mesmo. | Parcial | Implementado: E0592 (`tpImunidade` obrigatório e exclusivo de `tribISSQN`=2), E0172 (`regEspTrib`=0), E0435 (sem dedução), E0533 (sem BM), E0529. **Faltam no backend**: **E0580** (sem retenção: `tpRetISSQN` deve ser 1), **E0602** (sem alíquota), **E0585** (sem suspensão de exigibilidade). E1301/E1305/E1303 são calculadas pelo SEFIN (o app não envia `cLocIncid`). `dCompet` não muda de comportamento na RN. |
| Exportação: grupo `serv/comExt` | **Não** | — | — | **E0330**: com `tribISSQN`=3, ou tomador/intermediário no exterior, ou `cPaisPrestacao`, o grupo de comércio exterior (`mdPrestacao`, `vincPrest`, `tpMoeda`, `vServMoeda`, `mecAFComexP`, `mecAFComexT`, `movTempBens`, `nDI`, `nRE`, `mdic`) é **obrigatório**. O app não tem o grupo: **hoje não é possível emitir exportação de serviço válida.** |
| `cPaisResult` | Sim (`pais_resultado`) | — | Parcial | E0590 condiciona ao caso de exportação; não há cruzamento no app. |
| `serv/cServ/cNBS` (item da NBS) | Sim, **opcional** | "Código NBS" | **Não** | No leiaute RTC v1.01.03 `cNBS` é **1-1 (obrigatório)**; **E0316** exige que exista na tabela NBS (ANEXO_B); **E0318** o torna obrigatório quando há país no exterior. O app só valida 9 dígitos, não tem a tabela NBS e não obriga. Gap alto. A relação NBS × cTribNac vem do Anexo VIII, que o portal marca como *em desenvolvimento*. |
| `IBSCBS/cIndOp` (código indicador da operação) | Sim | 26 opções do Anexo VII com tipo + local do fornecimento | Parcial | Lista oficial completa. Cruzamentos da RN não implementados: **E0187/E0234** (tomador e endereço obrigatórios para 13 códigos), **E0931/E0932** (`cIndOp` 020101/020201/020301 **exigem** o grupo `IBSCBS/imovel` e os demais o proíbem), relação `cIndOp` × `cTribNac` × `cNBS` (EXXX, tabela em desenvolvimento). **Risco concreto**: para 07.05 a sugestão é 020201, que dispara E0931 — e o app não tem `IBSCBS/imovel` (tem só `serv/obra`). |
| `IBSCBS/valores/trib/gIBSCBS/CST` + `cClassTrib` | Sim | Seletor com CST e classe do Anexo VI | Sim | Derivação automática de `tribISSQN`/`tpImunidade` (E0958/E0959/E0970 respeitadas por construção). `cCredPres`, `gTribRegular`, `gDif` não existem no app — dependem de indicadores da classe (E0964/E0965/E0971). |
| `IBSCBS/tpOper` (tipo de operação) | **Não** | — | — | **E0903/E0904 confirmam exatamente a regra da demanda**: obrigatório se `tpEnteGov` informado **ou** `cTribNac` ∈ {25.05, 15.09, 17.12, 10.05}; proibido fora disso. Opções `TSRTCTpOper`: 1 fornecimento com pagamento posterior; 2 recebimento com fornecimento já realizado; 3 fornecimento com pagamento já realizado; 4 recebimento com fornecimento posterior; 5 concomitantes. |
| `IBSCBS/imovel` | **Não** | — | — | Ver E0931. Campos: `inscImobFisc`, `cCIB` (E0933: 7 + DV) ou `end`. |
| `IBSCBS/valores/gReeRepRes` (reembolso/repasse/ressarcimento) | **Não** | — | — | Opcional; afeta a base (E1530/E1531). Baixa prioridade até haver caso. |

### Etapa "Serviço" — informações complementares

| Campo oficial (XML) | Existe | Rótulo/opções | Condicional | Observação / gap |
|---|---|---|---|---|
| `serv/infoCompl/idDocTec` | Sim | "Resp. técnica (ART/RRT/DRT)", máx. 40 | n/a | OK. |
| `serv/infoCompl/docRef` | Sim | "Documento de referência", máx. 255 | Sim | E0420 (obrigatório quando `tpEmit` 2/3) não se aplica: o app só emite como prestador. |
| `serv/infoCompl/xInfComp` | Sim | "Informações complementares (xInfComp)", máx. 2000 | n/a | OK. |
| `serv/infoCompl/xPed` e `gItemPed/xItemPed` (nº do pedido / item) | **Não** | — | — | Leiaute: `xPed` 0-1 (1-60), `xItemPed` 1-99 (1-60). **Não há regra na RN nacional que os torne obrigatórios em B2B** — exigência municipal/segmentar não é verificável aqui. O DANFSe já imprime ambos quando existem no XML. |

### Etapa "Valores" (fora da lista da demanda, conferido de passagem)

| Campo | Situação |
|---|---|
| `vServ`, descontos, deduções (valor/percentual/documentos com fornecedor), `BM`, `exigSusp`, `pAliq`, retenções federais, `totTrib` nas 4 formas | Implementados com validação de coerência no payload e regras do ANEXO I em `regras.py`. |
| `vReceb` (E0423) | Só obrigatório para `tpEmit`=3 — não se aplica. |

### Regras transversais

| Regra | Situação |
|---|---|
| Validação no backend, não só no JS | **Atendida**: `payload.py` (Pydantic), `regras.py` (ANEXO I), `fila.validar_empresa`, e validação no **XSD oficial** na prévia e antes de assinar. As lacunas listadas são de *regra ausente*, não de regra só no front. |
| Endereço dual Brasil/Exterior | Tomador: **sim** (Brasil / exterior com NIF / exterior sem NIF; campos distintos; `endExt` com país, código postal, cidade, estado). Destinatário: **só Brasil na tela**. Intermediário: **nenhum endereço na tela**. Backend cobre os três. |
| PF × PJ, CPF × CNPJ × NIF, tomador no exterior sem inscrição | **Sim**: `Tomador` exige exatamente um entre CPF/CNPJ, NIF ou `cNaoNIF`. Gap: o backend aceita `cNaoNIF`=0, que a RN rejeita na emissão (**E0226/E0115/E0286** — "0" é só para compartilhamento pelo município). A tela oferece 1 e 2. |
| Rótulos literais iguais ao portal | **Não** são literais (ex.: "Tomador e intermediário", opções com código e travessão). Ressalva importante: o ADN valida o **XML**, não a tela — rótulo diferente não causa rejeição. Vale alinhar para reduzir erro de operação, não de rejeição. |
| Tamanhos do leiaute RTC | `xNome` de tomador/intermediário: **150** no leiaute; o app aceita 300 (o XSD pega na prévia, mas a mensagem é técnica). `toma/CAEPF` (0-1) não existe no app. |
| Emissão por tomador/intermediário (`tpEmit` 2/3) | Fora do escopo do app (só emite como prestador); regras E0029, E0034, E0129, E0420, E0423 não se aplicam. |
| Substituição (F4) | **E0061**: com MEI/ME-EPP, a substituta não pode alterar tomador, `dCompet` nem `vServ` — o app não confere. **E0070/E0072**: não substitui nota com manifestação de confirmação — o app não confere. |

## 2. Campos ausentes, com prioridade

| Prioridade | Campo / grupo | Por quê |
|---|---|---|
| **Alta** | `IBSCBS` como padrão + aviso por competência | E0900 diz obrigatório desde 05/01/2026; ainda não aplicado em produção, mas quando for, toda emissão sem o grupo cai. |
| **Alta** | `cNBS` obrigatório + tabela NBS (ANEXO_B) | Leiaute RTC 1-1; E0316/E0318. Hoje o campo é opcional e sem tabela. |
| **Alta** | `IBSCBS/imovel` | E0931: os `cIndOp` de imóvel (020101/020201/020301) o exigem — é o caso das obras de BH (07.05 → 020201). |
| **Alta** | `serv/comExt` | E0330: sem ele não há exportação de serviço válida. |
| **Alta** | Intermediário completo na tela: endereço dual, NIF/`cNaoNIF`, IM, fone, e-mail | E1388/E0293/E0264/E0281. Hoje o intermediário por CNPJ cai em E1388. |
| **Alta** | `tpEnteGov` + `xTpEnteGov` + `tpOper` + `gRefNFSe` | Compras governamentais e art. 254 (E0903–E0907, E1522/E1523, E1600/E1601). |
| Média | Destinatário no exterior na tela (+ NIF/`cNaoNIF`, complemento) | Backend pronto; falta layout dual. |
| Média | `xPed` / `xItemPed` | Sem regra nacional obrigatória; útil para B2B e o DANFSe já imprime. |
| Média | `cCredPres`, `gTribRegular`, `gDif` | Só quando a classe tributária exigir (E0964/E0965/E0971); hoje nenhuma classe derivada exige. |
| Baixa | `toma/CAEPF`, `adq`, `tpNFCredito`, `tpNFDebito`, `gReeRepRes` | Leiaute RTC; sem regra ativa localizada. |

## 3. Regras condicionais ausentes ou incorretas (backend)

| Código | Regra | Onde entra |
|---|---|---|
| E0900 | grupo `IBSCBS` obrigatório por competência ≥ 05/01/2026 (**aplicar como aviso** enquanto o SEFIN não rejeita) | `fila.avisos` / `regras.py` |
| E0187 / E0234 | 13 `cIndOp` exigem `toma` e endereço do tomador | `regras.py` |
| E0931 / E0932 | `cIndOp` de imóvel ⇄ grupo `imovel` | `regras.py` + `payload.IbsCbs` |
| E0903 / E0904 | `tpOper` obrigatório ⇄ `tpEnteGov` ou subitens 25.05/15.09/17.12/10.05 | `regras.py` |
| E0905 / E0906 | `gRefNFSe` ⇄ `tpOper` 2/3 | `regras.py` |
| E0580 / E0602 / E0585 | com `tribISSQN` 2/3/4: sem retenção, sem alíquota, sem suspensão | `payload.TributacaoMunicipal` |
| E0330 | exportação exige `comExt` | `regras.py` (após criar o grupo) |
| E0316 / E0318 | NBS existente e obrigatória | `payload.Servico` + tabela |
| E0226 / E0115 / E0286 | `cNaoNIF`=0 proibido na emissão | `payload.Tomador` |
| E0264 / E0293 | retenção pelo intermediário exige CNPJ/CPF e `endNac` | `regras.py` |
| E0061 | substituição por MEI/ME-EPP não altera tomador, competência e valor | `fila._problemas_substituicao` |
| Leiaute | `xNome` ≤ 150 | `payload.Tomador` |

## 4. Onde cada ajuste entra

| Arquivo | Ajustes |
|---|---|
| `plataforma/emissor/payload.py` | `IbsCbs`: `tp_ente_gov`, `x_tp_ente_gov`, `tp_oper`, `ref_nfse: list`, `imovel`; `Servico.nbs` obrigatório; novo `ComercioExterior`; `Tomador.nome` ≤ 150; recusar `motivo_sem_nif`="0"; `TributacaoMunicipal` proibir retenção/alíquota/suspensão em 2/3/4. |
| `plataforma/fiscal/dps.py` | montar `tpEnteGov`, `tpOper`, `gRefNFSe`, `imovel`, `comExt`, `xPed`/`gItemPed` — todos na ordem do XSD (`comExt` dentro de `serv`; `imovel` e `tpOper` dentro de `IBSCBS`). |
| `plataforma/fiscal/regras.py` | E0187, E0234 (ampliar), E0903–E0906, E0931/E0932, E0330, E0264/E0293, aviso E0900. |
| `plataforma/fiscal/ibscbs.py` | tabela `TSRTCTpOper`, `TSRTCTpEnteGov`; subitens do art. 254; conjunto de `cIndOp` de imóvel e dos que exigem tomador. |
| `plataforma/fiscal/` (novo) | tabela NBS (ANEXO_B do Manual Integrado) com busca, como `servicos_nacionais.py`. |
| `plataforma/emissor/fila.py` | E0061 na substituição; aviso E0900 em `avisos`. |
| `plataforma/web/templates/emissao.html` | intermediário completo (endereço dual + NIF); destinatário exterior; bloco "Compras governamentais" (Sim/Não → ente → tipo de operação → NFS-e referenciadas); "Imóvel" quando o `cIndOp` for de imóvel; comércio exterior quando exportação; NBS obrigatório com busca; nº do pedido/item; tooltips de conceito; rótulos alinhados ao portal. |
| `tests/` | um arquivo por bloco novo, no padrão de `test_ibscbs.py` (payload → DPS → XSD). |

## Ressalvas finais

- A tabela de regras é a v1.01.03 do Anexo VI (NT 004). A SE/CGNFS-e publicou depois as NT 007 e
  009 (RTC); não foram lidas aqui e podem ter mudado prazos e códigos.
- Regras "EXXX" na planilha ainda não têm código definitivo.
- O que o portal faz na **interface** (ordem das perguntas, tooltips, bloqueio de país) só se
  confirma usando o portal; esta auditoria confirma o que o **SEFIN rejeita**.
