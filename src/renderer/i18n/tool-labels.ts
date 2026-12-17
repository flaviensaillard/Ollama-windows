// src/renderer/i18n/tool-labels.ts
//
// P21: friendly, localized display names for every agent tool. Keyed by the tool name
// from sidecar.list_tools. Unknown / future tools fall back to the raw name.
// P127: labels for every tool added since P97 (rounded rectangle, slot, polyline, generators,
// drawing, batch, guidance, search/shell, topology, health, session, workflows).
// FR: French translation added for the "Assistant Solidworks Flavien" fork.

import type { LocaleName } from '../../shared/types';

type LabelMap = Record<string, { zh: string; en: string; fr: string }>;

export const TOOL_LABELS: LabelMap = {
  // view
  set_view_orientation: { zh: '设置视图方向', en: 'Set view orientation', fr: "Orientation de vue" },
  rotate_view: { zh: '旋转视图', en: 'Rotate view', fr: 'Rotation de la vue' },
  zoom_to_fit: { zh: '缩放至适合', en: 'Zoom to fit', fr: 'Zoom ajuster' },
  set_display_mode: { zh: '设置显示模式', en: 'Set display mode', fr: "Mode d'affichage" },
  capture_view: { zh: '截取视图', en: 'Capture view', fr: 'Capturer la vue' },
  analyze_view: { zh: '分析视图', en: 'Analyze view', fr: 'Analyser la vue' },
  // sketch
  start_sketch: { zh: '新建草图', en: 'Start sketch', fr: 'Nouvelle esquisse' },
  sketch_on_face: { zh: '在面上新建草图', en: 'Sketch on face', fr: 'Esquisse sur une face' },
  exit_sketch: { zh: '退出草图', en: 'Exit sketch', fr: "Quitter l'esquisse" },
  sketch_rectangle: { zh: '草图·矩形', en: 'Sketch rectangle', fr: 'Esquisse · rectangle' },
  sketch_rounded_rectangle: { zh: '草图·圆角矩形', en: 'Sketch rounded rectangle', fr: 'Esquisse · rectangle arrondi' },
  sketch_circle: { zh: '草图·圆', en: 'Sketch circle', fr: 'Esquisse · cercle' },
  sketch_line: { zh: '草图·直线', en: 'Sketch line', fr: 'Esquisse · ligne' },
  sketch_polyline: { zh: '草图·折线轮廓', en: 'Sketch polyline', fr: 'Esquisse · polyligne' },
  sketch_slot: { zh: '草图·槽', en: 'Sketch slot', fr: 'Esquisse · encoche' },
  sketch_centerline: { zh: '草图·中心线', en: 'Sketch centerline', fr: 'Esquisse · ligne médiane' },
  sketch_arc_center: { zh: '草图·圆心圆弧', en: 'Sketch center-arc', fr: 'Esquisse · arc centre' },
  sketch_polygon: { zh: '草图·多边形', en: 'Sketch polygon', fr: 'Esquisse · polygone' },
  sketch_fillet: { zh: '草图·圆角', en: 'Sketch fillet', fr: "Esquisse · arrondi" },
  add_sketch_relation: { zh: '添加草图几何关系', en: 'Add sketch relation', fr: "Ajouter une relation d'esquisse" },
  add_dimension: { zh: '添加尺寸', en: 'Add dimension', fr: 'Ajouter une cote' },
  // feature
  extrude: { zh: '拉伸', en: 'Extrude', fr: 'Extrusion' },
  cut_extrude: { zh: '拉伸切除', en: 'Cut-extrude', fr: 'Coupe par extrusion' },
  cut_face_outline: { zh: '沿面轮廓切除', en: 'Cut face outline', fr: 'Coupe le long du contour' },
  revolve: { zh: '旋转', en: 'Revolve', fr: 'Révolution' },
  fillet_edges: { zh: '边线圆角', en: 'Fillet edges', fr: 'Arrondi des arêtes' },
  fillet_all: { zh: '统一圆角半径', en: 'Fillet all', fr: 'Rayon uniforme (tous)' },
  chamfer: { zh: '倒角', en: 'Chamfer', fr: 'Chanfrein' },
  shell: { zh: '抽壳', en: 'Shell', fr: 'Coque' },
  linear_pattern: { zh: '线性阵列', en: 'Linear pattern', fr: 'Motif linéaire' },
  circular_pattern: { zh: '圆周阵列', en: 'Circular pattern', fr: 'Motif circulaire' },
  mirror_feature: { zh: '镜像特征', en: 'Mirror feature', fr: 'Fonction miroir' },
  modify_dimension: { zh: '修改尺寸', en: 'Modify dimension', fr: 'Modifier la cote' },
  suppress_feature: { zh: '压缩特征', en: 'Suppress feature', fr: 'Suspendre la fonction' },
  unsuppress_feature: { zh: '解除压缩特征', en: 'Unsuppress feature', fr: 'Réactiver la fonction' },
  delete_feature: { zh: '删除特征', en: 'Delete feature', fr: 'Supprimer la fonction' },
  rename_feature: { zh: '重命名特征', en: 'Rename feature', fr: 'Renommer la fonction' },
  build_part: { zh: '批量建模', en: 'Build part', fr: 'Construction par lots' },
  // generators
  create_spur_gear: { zh: '生成直齿轮', en: 'Create spur gear', fr: 'Créer un engrenage cylindrique' },
  create_stepped_shaft: { zh: '生成阶梯轴', en: 'Create stepped shaft', fr: 'Créer un arbre à paliers' },
  gear_pair_geometry: { zh: '齿轮副几何计算', en: 'Gear pair geometry', fr: 'Géométrie de paire d\'engrenages' },
  // topology (P123)
  list_faces: { zh: '列出面（带索引）', en: 'List faces', fr: 'Lister les faces' },
  list_edges: { zh: '列出边（带索引）', en: 'List edges', fr: 'Lister les arêtes' },
  get_selection: { zh: '读取当前选中', en: 'Get selection', fr: 'Lire la sélection' },
  select_entities: { zh: '按索引选择', en: 'Select by index', fr: 'Sélectionner par index' },
  // health (P124)
  edit_state: { zh: '编辑状态', en: 'Edit state', fr: "État d'édition" },
  feature_diagnostics: { zh: '特征错误诊断', en: 'Feature diagnostics', fr: 'Diagnostics de fonction' },
  diagnose_document: { zh: '文档健康检查', en: 'Diagnose document', fr: 'Diagnostic du document' },
  // query
  mass_properties: { zh: '质量属性', en: 'Mass properties', fr: 'Propriétés de masse' },
  bounding_box: { zh: '包围盒', en: 'Bounding box', fr: 'Boîte englobante' },
  list_features: { zh: '列出特征树', en: 'List features', fr: "Lister l'arbre de fonctions" },
  list_components: { zh: '列出装配体组件', en: 'List components', fr: 'Lister les composants' },
  check_interference: { zh: '干涉检查', en: 'Check interference', fr: 'Vérifier les interférences' },
  get_custom_properties: { zh: '读取自定义属性', en: 'Get custom properties', fr: 'Lire les propriétés personnalisées' },
  measure_selection: { zh: '测量所选', en: 'Measure selection', fr: 'Mesurer la sélection' },
  sw_status: { zh: 'SolidWorks 状态', en: 'SolidWorks status', fr: 'État de SolidWorks' },
  sw_diagnostics: { zh: '连接诊断', en: 'Connection diagnostics', fr: 'Diagnostic de connexion' },
  // assembly
  insert_component: { zh: '插入组件', en: 'Insert component', fr: 'Insérer un composant' },
  add_mate: { zh: '添加配合', en: 'Add mate', fr: 'Ajouter une contrainte' },
  suppress_component: { zh: '压缩组件', en: 'Suppress component', fr: 'Suspendre le composant' },
  unsuppress_component: { zh: '解除压缩组件', en: 'Unsuppress component', fr: 'Réactiver le composant' },
  // document
  new_part: { zh: '新建零件', en: 'New part', fr: 'Nouvelle pièce' },
  new_assembly: { zh: '新建装配体', en: 'New assembly', fr: 'Nouvel assemblage' },
  new_drawing: { zh: '新建工程图', en: 'New drawing', fr: 'Nouveau plan' },
  open_document: { zh: '打开文档', en: 'Open document', fr: 'Ouvrir un document' },
  save_document: { zh: '保存文档', en: 'Save document', fr: 'Enregistrer le document' },
  save_as: { zh: '另存为', en: 'Save as', fr: 'Enregistrer sous' },
  set_material: { zh: '设置材料', en: 'Set material', fr: 'Définir le matériau' },
  rebuild_model: { zh: '重建模型', en: 'Rebuild model', fr: 'Reconstruire le modèle' },
  set_custom_property: { zh: '写入自定义属性', en: 'Set custom property', fr: 'Écrire une propriété personnalisée' },
  create_configuration: { zh: '新建配置', en: 'Create configuration', fr: 'Créer une configuration' },
  activate_configuration: { zh: '切换配置', en: 'Activate configuration', fr: 'Activer une configuration' },
  add_equation: { zh: '添加方程式', en: 'Add equation', fr: 'Ajouter une équation' },
  export_session: { zh: '导出会话脚本', en: 'Export session script', fr: 'Exporter le script de session' },
  // drawing
  create_drawing_of: { zh: '生成工程图', en: 'Create drawing', fr: 'Créer un plan' },
  add_drawing_view: { zh: '添加视图', en: 'Add drawing view', fr: 'Ajouter une vue' },
  add_section_view: { zh: '添加剖视图', en: 'Add section view', fr: 'Ajouter une vue en section' },
  insert_model_dimensions: { zh: '插入模型尺寸', en: 'Insert model dimensions', fr: 'Insérer les cotes du modèle' },
  insert_bom: { zh: '插入材料明细表', en: 'Insert BOM', fr: 'Insérer la nomenclature' },
  add_drawing_note: { zh: '添加注释', en: 'Add note', fr: 'Ajouter une note' },
  list_drawing_views: { zh: '列出工程图视图', en: 'List drawing views', fr: 'Lister les vues du plan' },
audit_drawing: { zh: '审计图纸', en: 'Audit drawing', fr: 'Auditer le plan' },
  // reference
  create_plane: { zh: '创建基准面', en: 'Create plane', fr: 'Créer un plan' },
  create_axis: { zh: '创建基准轴', en: 'Create axis', fr: 'Créer un axe' },
  create_reference_point: { zh: '创建参考点', en: 'Create reference point', fr: 'Créer un point de référence' },
  // export
  export_stl: { zh: '导出 STL', en: 'Export STL', fr: 'Exporter en STL' },
  export_file: { zh: '导出文件', en: 'Export file', fr: 'Exporter un fichier' },
  batch_export: { zh: '批量导出', en: 'Batch export', fr: 'Export en lot' },
  // meta
  read_guidance: { zh: '读取规则', en: 'Read guidance', fr: 'Lire les consignes' },
  search_files: { zh: '搜索文件', en: 'Search files', fr: 'Rechercher des fichiers' },
  run_shell: { zh: '运行命令', en: 'Run shell', fr: 'Exécuter une commande' },
  run_macro: { zh: '运行宏', en: 'Run macro', fr: 'Exécuter une macro' },
};

/** Friendly label for a tool, in the given locale. Falls back to the raw name. */
export function toolLabel(name: string, locale: LocaleName): string {
  const e = TOOL_LABELS[name];
  if (!e) return name;
  if (locale === 'zh') return e.zh;
  if (locale === 'fr') return e.fr;
  return e.en;
}
