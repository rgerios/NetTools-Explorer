import React, { useEffect, useRef, useState } from 'react';
import { Box, HardDrive, Image as ImageIcon, Link2, Map, Monitor, Phone, Plus, Router, Server, Trash2, Wifi, X } from 'lucide-react';
import { DiagramThumb, useDiagramImage } from './DiagramImage';
import { errorText } from './errors';
import { BTN, CARD, PageHeader } from './ui';

const API = '/api';

const MANUAL_NODE_ICONS = {
  switch: Server,
  phone: Phone,
  pc: Monitor,
  server: HardDrive,
  router: Router,
  ap: Wifi,
  generic: Box,
};

export default function ManualTopologyView({ authFetch, isAdmin, switches, pushToast }) {
  const [manualDiagrams, setManualDiagrams] = useState([]);
  const [selectedDiagramId, setSelectedDiagramId] = useState(null);
  const [diagramDetail, setDiagramDetail] = useState(null);
  const [newDiagramName, setNewDiagramName] = useState('');
  const [addNodeForm, setAddNodeForm] = useState({ switch_id: '', label: '', icon: 'generic' });
  const [connectMode, setConnectMode] = useState(false);
  const [connectFromId, setConnectFromId] = useState(null);
  const [draggingNodeId, setDraggingNodeId] = useState(null);
  const manualCanvasRef = useRef(null);

  const diagramImage = useDiagramImage(diagramDetail, authFetch);

  const fetchManualDiagrams = async () => {
    const res = await authFetch(`${API}/manual-topology`);
    if (res.ok) setManualDiagrams(await res.json());
  };

  const fetchDiagramDetail = async (id) => {
    const res = await authFetch(`${API}/manual-topology/${id}`);
    if (res.ok) setDiagramDetail(await res.json());
  };

  const handleSelectDiagram = (id) => {
    setSelectedDiagramId(id);
    setConnectMode(false);
    setConnectFromId(null);
    fetchDiagramDetail(id);
  };

  const handleCreateDiagram = async (e) => {
    e.preventDefault();
    if (!newDiagramName.trim()) return;
    const res = await authFetch(`${API}/manual-topology`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name: newDiagramName.trim() }),
    });
    if (res.ok) {
      const data = await res.json();
      setNewDiagramName('');
      await fetchManualDiagrams();
      handleSelectDiagram(data.id);
      pushToast('Topologia manual criada.', 'success');
    } else {
      pushToast('Erro ao criar topologia manual.', 'error');
    }
  };

  const handleDeleteDiagram = async (id) => {
    if (!confirm('Remover esta topologia manual, incluindo imagem, elementos e conexões?')) return;
    const res = await authFetch(`${API}/manual-topology/${id}`, { method: 'DELETE' });
    if (res.ok) {
      if (selectedDiagramId === id) {
        setSelectedDiagramId(null);
        setDiagramDetail(null);
      }
      fetchManualDiagrams();
      pushToast('Topologia manual removida.', 'success');
    }
  };

  const handleUploadBackground = async (e) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file || !selectedDiagramId) return;
    const fd = new FormData();
    fd.append('file', file);
    const res = await authFetch(`${API}/manual-topology/${selectedDiagramId}/background`, {
      method: 'POST',
      body: fd,
    });
    if (res.ok) {
      pushToast('Imagem de fundo atualizada.', 'success');
      fetchDiagramDetail(selectedDiagramId);
    } else {
      pushToast(res.status === 413 ? 'Imagem maior que o permitido (8 MB).' : await errorText(res, 'Erro ao enviar imagem.'), 'error');
    }
  };

  const handleAddNode = async (e) => {
    e.preventDefault();
    if (!selectedDiagramId) return;
    const fromSwitch = addNodeForm.switch_id ? switches.find((s) => s.id === Number(addNodeForm.switch_id)) : null;
    const label = fromSwitch ? fromSwitch.name : addNodeForm.label.trim();
    if (!label) return;
    const payload = {
      switch_id: fromSwitch ? fromSwitch.id : null,
      label,
      icon: fromSwitch ? 'switch' : addNodeForm.icon,
      x: 50,
      y: 50,
    };
    const res = await authFetch(`${API}/manual-topology/${selectedDiagramId}/nodes`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    if (res.ok) {
      setAddNodeForm({ switch_id: '', label: '', icon: 'generic' });
      fetchDiagramDetail(selectedDiagramId);
    } else {
      pushToast('Erro ao adicionar elemento.', 'error');
    }
  };

  const handleUpdateNodePosition = async (nodeId, x, y) => {
    await authFetch(`${API}/manual-topology/${selectedDiagramId}/nodes/${nodeId}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ x, y }),
    });
  };

  const handleDeleteNode = async (nodeId) => {
    const res = await authFetch(`${API}/manual-topology/${selectedDiagramId}/nodes/${nodeId}`, {
      method: 'DELETE',
    });
    if (res.ok) fetchDiagramDetail(selectedDiagramId);
  };

  const handleDeleteEdge = async (edgeId) => {
    const res = await authFetch(`${API}/manual-topology/${selectedDiagramId}/edges/${edgeId}`, {
      method: 'DELETE',
    });
    if (res.ok) fetchDiagramDetail(selectedDiagramId);
  };

  const handleNodePointerDown = (e, node) => {
    if (!isAdmin) return;
    e.stopPropagation();
    e.preventDefault();
    if (connectMode) {
      if (!connectFromId) {
        setConnectFromId(node.id);
      } else if (connectFromId !== node.id) {
        (async () => {
          const res = await authFetch(`${API}/manual-topology/${selectedDiagramId}/edges`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ from_node_id: connectFromId, to_node_id: node.id }),
          });
          if (res.ok) {
            fetchDiagramDetail(selectedDiagramId);
            pushToast('Conexão criada.', 'success');
          }
        })();
        setConnectFromId(null);
        setConnectMode(false);
      }
      return;
    }
    setDraggingNodeId(node.id);
  };

  const handleCanvasPointerMove = (e) => {
    if (!draggingNodeId || !manualCanvasRef.current) return;
    const rect = manualCanvasRef.current.getBoundingClientRect();
    const x = Math.min(100, Math.max(0, ((e.clientX - rect.left) / rect.width) * 100));
    const y = Math.min(100, Math.max(0, ((e.clientY - rect.top) / rect.height) * 100));
    setDiagramDetail((prev) =>
      prev ? { ...prev, nodes: prev.nodes.map((n) => (n.id === draggingNodeId ? { ...n, x, y } : n)) } : prev
    );
  };

  const handleCanvasPointerUp = () => {
    if (draggingNodeId) {
      const node = diagramDetail?.nodes.find((n) => n.id === draggingNodeId);
      if (node) handleUpdateNodePosition(node.id, node.x, node.y);
      setDraggingNodeId(null);
    }
  };

  useEffect(() => {
    fetchManualDiagrams();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <div className="space-y-5 animate-view">
      <PageHeader
        icon={Map}
        title="Topologia Manual"
        subtitle="Documente a rede do seu jeito: suba a planta do local e posicione switches e dispositivos manualmente"
      />

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="space-y-3">
          {isAdmin && (
            <form onSubmit={handleCreateDiagram} className={`${CARD} p-3 flex gap-2`}>
              <input
                value={newDiagramName}
                onChange={(e) => setNewDiagramName(e.target.value)}
                placeholder="Nome da topologia (ex: Planta Hospital)"
                className="flex-1 min-w-0 bg-slate-50 dark:bg-slate-700/40 border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2 text-xs"
              />
              <button type="submit" className={BTN.primary}>
                <Plus className="w-3.5 h-3.5" /> Nova
              </button>
            </form>
          )}

          <div className="space-y-2">
            {manualDiagrams.map((d) => (
              <div
                key={d.id}
                onClick={() => handleSelectDiagram(d.id)}
                className={`nt-card p-3.5 rounded-2xl border cursor-pointer transition-all duration-150 flex items-center gap-3 ${
                  selectedDiagramId === d.id
                    ? 'bg-emerald-50 dark:bg-[#12302f] border-emerald-400 dark:border-emerald-500/60 ring-1 ring-emerald-300 dark:ring-emerald-500/30'
                    : 'bg-white dark:bg-slate-800 border-slate-200 dark:border-slate-700 hover:border-emerald-200 dark:hover:border-emerald-500/30'
                }`}
              >
                <div className="w-9 h-9 rounded-lg bg-slate-100 dark:bg-slate-700 flex items-center justify-center shrink-0 overflow-hidden">
                  {d.background_image_url ? (
                    <DiagramThumb diagram={d} authFetch={authFetch} />
                  ) : (
                    <Map className="w-4 h-4 text-slate-400" />
                  )}
                </div>
                <div className="min-w-0 flex-1">
                  <div className="text-sm font-semibold text-slate-900 dark:text-slate-50 truncate">{d.name}</div>
                  <div className="text-[10px] text-slate-400 dark:text-slate-500">
                    Atualizado em {new Date(d.updated_at + 'Z').toLocaleDateString('pt-BR')}
                  </div>
                </div>
                {isAdmin && (
                  <button
                    onClick={(e) => {
                      e.stopPropagation();
                      handleDeleteDiagram(d.id);
                    }}
                    className="text-rose-500 hover:text-rose-700 shrink-0"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                )}
              </div>
            ))}
            {manualDiagrams.length === 0 && (
              <div className="text-xs text-slate-500 dark:text-slate-400 text-center py-8 px-4 bg-white dark:bg-slate-800 rounded-2xl border border-dashed border-slate-200 dark:border-slate-700">
                Nenhuma topologia manual criada ainda.
              </div>
            )}
          </div>
        </div>

        <div className="lg:col-span-2">
          {diagramDetail ? (
            <div className={`${CARD} p-4 space-y-3`}>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-base font-bold text-slate-900 dark:text-slate-50">{diagramDetail.name}</h3>
                {isAdmin && (
                  <div className="flex flex-wrap items-center gap-1.5">
                    <label className={BTN.ghost + ' cursor-pointer'}>
                      <ImageIcon className="w-3.5 h-3.5" />
                      {diagramDetail.background_image_url ? 'Trocar Imagem' : 'Enviar Imagem'}
                      <input type="file" accept="image/png,image/jpeg,image/svg+xml,image/webp" onChange={handleUploadBackground} className="hidden" />
                    </label>
                    <button
                      onClick={() => {
                        setConnectMode((v) => !v);
                        setConnectFromId(null);
                      }}
                      className={`inline-flex items-center justify-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-semibold border transition ${
                        connectMode
                          ? 'bg-amber-500 text-white border-amber-500'
                          : 'bg-white dark:bg-slate-800 hover:bg-slate-50 dark:hover:bg-slate-700 text-slate-600 dark:text-slate-300 border-slate-200 dark:border-slate-700'
                      }`}
                    >
                      <Link2 className="w-3.5 h-3.5" />
                      {connectMode ? (connectFromId ? 'Escolha o destino...' : 'Escolha a origem...') : 'Conectar'}
                    </button>
                  </div>
                )}
              </div>

              {isAdmin && (
                <form onSubmit={handleAddNode} className="flex flex-wrap items-center gap-2 bg-slate-50 dark:bg-slate-700/40 border border-slate-200 dark:border-slate-700 rounded-xl p-2.5">
                  <select
                    value={addNodeForm.switch_id}
                    onChange={(e) => setAddNodeForm({ ...addNodeForm, switch_id: e.target.value })}
                    className="bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-lg px-2.5 py-1.5 text-xs"
                  >
                    <option value="">+ Elemento genérico...</option>
                    {switches.map((s) => (
                      <option key={s.id} value={s.id}>
                        Switch: {s.name}
                      </option>
                    ))}
                  </select>
                  {!addNodeForm.switch_id && (
                    <>
                      <input
                        value={addNodeForm.label}
                        onChange={(e) => setAddNodeForm({ ...addNodeForm, label: e.target.value })}
                        placeholder="Rótulo (ex: Telefone Recepção)"
                        className="bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-lg px-2.5 py-1.5 text-xs flex-1 min-w-[140px]"
                      />
                      <select
                        value={addNodeForm.icon}
                        onChange={(e) => setAddNodeForm({ ...addNodeForm, icon: e.target.value })}
                        className="bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-lg px-2.5 py-1.5 text-xs"
                      >
                        <option value="generic">Genérico</option>
                        <option value="phone">Telefone</option>
                        <option value="pc">Estação/PC</option>
                        <option value="server">Servidor</option>
                        <option value="router">Roteador</option>
                        <option value="ap">Access Point</option>
                      </select>
                    </>
                  )}
                  <button type="submit" className={BTN.secondary}>
                    <Plus className="w-3.5 h-3.5" /> Adicionar
                  </button>
                </form>
              )}

              <div
                ref={manualCanvasRef}
                onPointerMove={handleCanvasPointerMove}
                onPointerUp={handleCanvasPointerUp}
                onPointerLeave={handleCanvasPointerUp}
                style={{
                  aspectRatio: '16 / 9',
                  backgroundImage: diagramImage ? `url(${diagramImage})` : undefined,
                  backgroundSize: 'cover',
                  backgroundPosition: 'center',
                }}
                className="relative w-full rounded-2xl border border-slate-200 dark:border-slate-700 overflow-hidden bg-slate-100 dark:bg-slate-900"
              >
                <svg className="absolute inset-0 w-full h-full pointer-events-none">
                  {diagramDetail.edges.map((edge) => {
                    const from = diagramDetail.nodes.find((n) => n.id === edge.from_node_id);
                    const to = diagramDetail.nodes.find((n) => n.id === edge.to_node_id);
                    if (!from || !to) return null;
                    return (
                      <line
                        key={edge.id}
                        x1={`${from.x}%`}
                        y1={`${from.y}%`}
                        x2={`${to.x}%`}
                        y2={`${to.y}%`}
                        stroke="#10b981"
                        strokeWidth="2.5"
                      />
                    );
                  })}
                </svg>

                {diagramDetail.nodes.map((node) => {
                  const NodeIcon = MANUAL_NODE_ICONS[node.icon] || Box;
                  return (
                    <div
                      key={node.id}
                      onPointerDown={(e) => handleNodePointerDown(e, node)}
                      style={{ left: `${node.x}%`, top: `${node.y}%`, touchAction: 'none' }}
                      className={`absolute -translate-x-1/2 -translate-y-1/2 flex flex-col items-center gap-1 select-none group ${
                        isAdmin ? (connectMode ? 'cursor-pointer' : 'cursor-move') : ''
                      }`}
                    >
                      <div
                        className={`w-10 h-10 rounded-xl flex items-center justify-center text-white shadow-md ${
                          connectFromId === node.id ? 'ring-2 ring-amber-400' : ''
                        }`}
                        style={{ backgroundColor: node.color }}
                      >
                        <NodeIcon className="w-5 h-5" />
                      </div>
                      <span className="text-[10px] font-semibold bg-white/90 dark:bg-slate-800/90 px-1.5 py-0.5 rounded shadow-sm text-slate-800 dark:text-slate-100 whitespace-nowrap max-w-[110px] truncate">
                        {node.label}
                      </span>
                      {isAdmin && !connectMode && (
                        <button
                          onPointerDown={(e) => e.stopPropagation()}
                          onClick={(e) => {
                            e.stopPropagation();
                            handleDeleteNode(node.id);
                          }}
                          className="absolute -top-2 -right-2 w-4 h-4 rounded-full bg-rose-500 text-white flex items-center justify-center opacity-0 group-hover:opacity-100 focus-visible:opacity-100 [@media(hover:none)]:opacity-100 transition"
                        >
                          <X className="w-2.5 h-2.5" />
                        </button>
                      )}
                    </div>
                  );
                })}

                {diagramDetail.nodes.length === 0 && (
                  <div className="absolute inset-0 flex items-center justify-center text-xs text-slate-400 dark:text-slate-500 text-center px-6">
                    {isAdmin
                      ? 'Envie uma imagem de fundo (opcional) e adicione elementos acima para começar.'
                      : 'Esta topologia ainda não possui elementos.'}
                  </div>
                )}
              </div>

              {diagramDetail.edges.length > 0 && isAdmin && (
                <div className="flex flex-wrap gap-1.5">
                  {diagramDetail.edges.map((edge) => {
                    const from = diagramDetail.nodes.find((n) => n.id === edge.from_node_id);
                    const to = diagramDetail.nodes.find((n) => n.id === edge.to_node_id);
                    return (
                      <span
                        key={edge.id}
                        className="inline-flex items-center gap-1.5 text-[11px] bg-slate-50 dark:bg-slate-700/40 border border-slate-200 dark:border-slate-700 rounded-full pl-2.5 pr-1.5 py-1"
                      >
                        {from?.label || '?'} ↔ {to?.label || '?'}
                        <button onClick={() => handleDeleteEdge(edge.id)} className="text-rose-500 hover:text-rose-700">
                          <X className="w-3 h-3" />
                        </button>
                      </span>
                    );
                  })}
                </div>
              )}
            </div>
          ) : (
            <div className="h-64 flex items-center justify-center text-sm text-slate-400 bg-white dark:bg-slate-800 border border-dashed border-slate-200 dark:border-slate-700 rounded-2xl">
              Selecione ou crie uma topologia manual para começar a documentar.
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
