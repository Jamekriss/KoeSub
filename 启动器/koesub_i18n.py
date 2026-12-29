# -*- coding: utf-8 -*-
"""KoeSub 界面多语言（默认简体中文）。

用法：
    import koesub_i18n as i18n
    i18n.set_language("en")
    i18n.tr("生成字幕")          # -> "Generate Subtitles"
    i18n.tr("未知字符串")        # 没有译文时原样返回简体中文

语言：
    zh-CN 简体中文（默认） / zh-TW 繁體中文 / en English / ja 日本語 / ko 한국어 /
    es Español / ru Русский / fr Français / de Deutsch

说明：
- 简体→繁體使用 zh_tw（OpenCC s2twp 预生成）整句对照 + 单字回退，动态拼接的文本也能转。
- en / ja / ko 覆盖工具栏、菜单、导航、页面标题、主要卡片与按钮、桌宠气泡；
  es / ru / fr / de 覆盖工具栏、菜单、导航、页面标题与主要按钮；未收录的文本回退简体中文。
"""
from __future__ import annotations

LANGUAGES = [
    ("zh-CN", "简体中文"),
    ("zh-TW", "繁體中文"),
    ("en", "English"),
    ("ja", "日本語"),
    ("ko", "한국어"),
    ("es", "Español"),
    ("ru", "Русский"),
    ("fr", "Français"),
    ("de", "Deutsch"),
]
DEFAULT = "zh-CN"

_ALIASES = {
    "zh": "zh-CN", "zh-cn": "zh-CN", "zh-hans": "zh-CN", "chs": "zh-CN", "cn": "zh-CN",
    "zh-tw": "zh-TW", "zh-hk": "zh-TW", "zh-hant": "zh-TW", "cht": "zh-TW", "tw": "zh-TW",
    "en": "en", "en-us": "en", "en-gb": "en", "english": "en",
    "ja": "ja", "ja-jp": "ja", "jp": "ja", "japanese": "ja",
    "ko": "ko", "ko-kr": "ko", "kr": "ko", "korean": "ko",
    "es": "es", "es-es": "es", "spanish": "es",
    "ru": "ru", "ru-ru": "ru", "russian": "ru",
    "fr": "fr", "fr-fr": "fr", "french": "fr",
    "de": "de", "de-de": "de", "german": "de",
}

_COMMON = {
    # 导航 / 工具栏
    "工作区": ("Workbench", "ワークスペース", "작업 공간", "Espacio de trabajo", "Рабочая область", "Espace de travail", "Arbeitsbereich"),
    "资源": ("Resources", "リソース", "리소스", "Recursos", "Ресурсы", "Ressources", "Ressourcen"),
    "系统": ("System", "システム", "시스템", "Sistema", "Система", "Système", "System"),
    "生成字幕": ("Generate Subtitles", "字幕生成", "자막 생성", "Generar subtítulos", "Создать субтитры", "Générer des sous-titres", "Untertitel erzeugen"),
    "预览校对": ("Preview & Proofread", "プレビュー・校正", "미리보기·교정", "Vista previa y corrección", "Просмотр и правка", "Aperçu et relecture", "Vorschau & Korrektur"),
    "预览与校对": ("Preview & Proofread", "プレビュー・校正", "미리보기·교정", "Vista previa y corrección", "Просмотр и правка", "Aperçu et relecture", "Vorschau & Korrektur"),
    "模型管理": ("Models", "モデル管理", "모델 관리", "Modelos", "Модели", "Modèles", "Modelle"),
    "运行日志": ("Logs", "実行ログ", "실행 로그", "Registro", "Журнал", "Journal", "Protokoll"),
    "外观与布局": ("Appearance & Layout", "外観とレイアウト", "외관 및 레이아웃", "Apariencia y diseño", "Внешний вид и макет", "Apparence et mise en page", "Erscheinungsbild & Layout"),
    "关于 KoeSub": ("About KoeSub", "KoeSub について", "KoeSub 정보", "Acerca de KoeSub", "О KoeSub", "À propos de KoeSub", "Über KoeSub"),
    "开始生成": ("Start", "生成開始", "생성 시작", "Iniciar", "Запуск", "Démarrer", "Starten"),
    "打开视频": ("Open Video", "動画を開く", "동영상 열기", "Abrir vídeo", "Открыть видео", "Ouvrir une vidéo", "Video öffnen"),
    "导出 SRT": ("Export SRT", "SRT を書き出す", "SRT 내보내기", "Exportar SRT", "Экспорт SRT", "Exporter SRT", "SRT exportieren"),
    "导出 ASS": ("Export ASS", "ASS を書き出す", "ASS 내보내기", "Exportar ASS", "Экспорт ASS", "Exporter ASS", "ASS exportieren"),
    "布局": ("Layout", "レイアウト", "레이아웃", "Diseño", "Макет", "Mise en page", "Layout"),
    # 菜单
    "文件": ("File", "ファイル", "파일", "Archivo", "Файл", "Fichier", "Datei"),
    "编辑": ("Edit", "編集", "편집", "Editar", "Правка", "Édition", "Bearbeiten"),
    "视图": ("View", "表示", "보기", "Ver", "Вид", "Affichage", "Ansicht"),
    "工具": ("Tools", "ツール", "도구", "Herramientas", "Инструменты", "Outils", "Werkzeuge"),
    "帮助": ("Help", "ヘルプ", "도움말", "Ayuda", "Справка", "Aide", "Hilfe"),
    "选择视频…": ("Choose Video…", "動画を選択…", "동영상 선택…", "Elegir vídeo…", "Выбрать видео…", "Choisir une vidéo…", "Video auswählen…"),
    "选择文件夹…": ("Choose Folder…", "フォルダーを選択…", "폴더 선택…", "Elegir carpeta…", "Выбрать папку…", "Choisir un dossier…", "Ordner auswählen…"),
    "打开字幕文件…": ("Open Subtitle File…", "字幕ファイルを開く…", "자막 파일 열기…", "Abrir archivo de subtítulos…", "Открыть файл субтитров…", "Ouvrir un fichier de sous-titres…", "Untertiteldatei öffnen…"),
    "导出 SRT…": ("Export SRT…", "SRT を書き出す…", "SRT 내보내기…", "Exportar SRT…", "Экспорт SRT…", "Exporter SRT…", "SRT exportieren…"),
    "导出 ASS…": ("Export ASS…", "ASS を書き出す…", "ASS 내보내기…", "Exportar ASS…", "Экспорт ASS…", "Exporter ASS…", "ASS exportieren…"),
    "打开输出目录": ("Open Output Folder", "出力フォルダーを開く", "출력 폴더 열기", "Abrir carpeta de salida", "Открыть папку вывода", "Ouvrir le dossier de sortie", "Ausgabeordner öffnen"),
    "退出": ("Exit", "終了", "종료", "Salir", "Выход", "Quitter", "Beenden"),
    "撤销": ("Undo", "元に戻す", "실행 취소", "Deshacer", "Отменить", "Annuler", "Rückgängig"),
    "重做": ("Redo", "やり直し", "다시 실행", "Rehacer", "Повторить", "Rétablir", "Wiederholen"),
    "新增字幕": ("Add Subtitle", "字幕を追加", "자막 추가", "Añadir subtítulo", "Добавить субтитр", "Ajouter un sous-titre", "Untertitel hinzufügen"),
    "删除选中字幕": ("Delete Selected", "選択した字幕を削除", "선택한 자막 삭제", "Eliminar seleccionado", "Удалить выбранное", "Supprimer la sélection", "Ausgewählte löschen"),
    "复制字幕文本": ("Copy Subtitle Text", "字幕テキストをコピー", "자막 텍스트 복사", "Copiar texto", "Копировать текст", "Copier le texte", "Untertiteltext kopieren"),
    "搜索字幕": ("Search Subtitles", "字幕を検索", "자막 검색", "Buscar subtítulos", "Поиск субтитров", "Rechercher des sous-titres", "Untertitel suchen"),
    "字幕预览与校对": ("Subtitle Preview & Proofread", "字幕プレビューと校正", "자막 미리보기·교정", "Vista previa y corrección de subtítulos", "Просмотр и правка субтитров", "Aperçu et relecture des sous-titres", "Untertitelvorschau & Korrektur"),
    "显示 / 隐藏侧边栏": ("Show / Hide Sidebar", "サイドバーの表示 / 非表示", "사이드바 표시 / 숨기기", "Mostrar / ocultar barra lateral", "Показать / скрыть боковую панель", "Afficher / masquer la barre latérale", "Seitenleiste ein-/ausblenden"),
    "显示 / 隐藏快捷键卡片": ("Show / Hide Shortcut Card", "ショートカットカードの表示 / 非表示", "단축키 카드 표시 / 숨기기", "Mostrar / ocultar tarjeta de atajos", "Показать / скрыть карточку горячих клавиш", "Afficher / masquer la carte des raccourcis", "Tastenkürzel-Karte ein-/ausblenden"),
    "工作区预设：标准布局": ("Workspace: Standard", "ワークスペース：標準", "작업 공간: 표준", "Espacio: estándar", "Рабочая область: стандарт", "Espace : standard", "Arbeitsbereich: Standard"),
    "工作区预设：预览优先": ("Workspace: Preview First", "ワークスペース：プレビュー優先", "작업 공간: 미리보기 우선", "Espacio: vista previa primero", "Рабочая область: приоритет просмотра", "Espace : aperçu prioritaire", "Arbeitsbereich: Vorschau zuerst"),
    "工作区预设：校对优先": ("Workspace: Proofread First", "ワークスペース：校正優先", "작업 공간: 교정 우선", "Espacio: corrección primero", "Рабочая область: приоритет правки", "Espace : relecture prioritaire", "Arbeitsbereich: Korrektur zuerst"),
    "聚焦预览区模式": ("Focus Preview Mode", "プレビュー集中モード", "미리보기 집중 모드", "Modo de vista previa", "Режим фокуса на просмотре", "Mode aperçu", "Vorschau-Fokusmodus"),
    "播放 / 暂停": ("Play / Pause", "再生 / 一時停止", "재생 / 일시정지", "Reproducir / pausar", "Воспроизведение / пауза", "Lecture / pause", "Wiedergabe / Pause"),
    "重播": ("Replay", "最初から再生", "다시 재생", "Repetir", "Повторить", "Rejouer", "Erneut abspielen"),
    "上一句": ("Previous Line", "前の字幕", "이전 자막", "Línea anterior", "Предыдущая строка", "Ligne précédente", "Vorherige Zeile"),
    "下一句": ("Next Line", "次の字幕", "다음 자막", "Línea siguiente", "Следующая строка", "Ligne suivante", "Nächste Zeile"),
    "开始生成字幕": ("Start Generating", "生成を開始", "생성 시작", "Iniciar generación", "Начать создание", "Lancer la génération", "Erzeugung starten"),
    "停止生成": ("Stop", "停止", "중지", "Detener", "Остановить", "Arrêter", "Stoppen"),
    "下一套界面主题…": ("Next Theme…", "次のテーマへ…", "다음 테마…", "Siguiente tema…", "Следующая тема…", "Thème suivant…", "Nächstes Design…"),
    "终端运行完整模型检查": ("Run Full Model Check", "モデルの完全チェックを実行", "전체 모델 검사 실행", "Ejecutar comprobación completa", "Полная проверка моделей", "Vérification complète des modèles", "Vollständige Modellprüfung"),
    "安装 / 更新右键菜单": ("Install / Update Context Menu", "右クリックメニューをインストール / 更新", "마우스 오른쪽 메뉴 설치 / 업데이트", "Instalar / actualizar menú contextual", "Установить / обновить контекстное меню", "Installer / mettre à jour le menu contextuel", "Kontextmenü installieren / aktualisieren"),
    "使用文档": ("Documentation", "ドキュメント", "문서", "Documentación", "Документация", "Documentation", "Dokumentation"),
    "模型下载说明": ("Model Download Guide", "モデルダウンロード手順", "모델 다운로드 안내", "Guía de descarga de modelos", "Руководство по загрузке моделей", "Guide de téléchargement des modèles", "Modell-Download-Anleitung"),
    "GitHub 项目主页": ("GitHub Project", "GitHub プロジェクト", "GitHub 프로젝트", "Proyecto en GitHub", "Проект на GitHub", "Projet GitHub", "GitHub-Projekt"),
    "问题反馈 Issues": ("Report Issues", "問題報告 (Issues)", "문제 신고 (Issues)", "Informar de problemas", "Сообщить о проблеме", "Signaler un problème", "Problem melden"),
    "字幕与 OCR 工作台": ("Subtitle & OCR Workbench", "字幕・OCR ワークベンチ", "자막·OCR 워크벤치", "Estación de subtítulos y OCR", "Рабочая станция субтитров и OCR", "Atelier sous-titres et OCR", "Untertitel- & OCR-Werkbank"),
    "字幕识别与翻译工作台": ("Subtitle Recognition & Translation Workbench", "字幕認識・翻訳ワークベンチ", "자막 인식·번역 워크벤치", "Estación de reconocimiento y traducción de subtítulos", "Станция распознавания и перевода субтитров", "Atelier de reconnaissance et traduction de sous-titres", "Untertitel-Erkennung & Übersetzung"),
    # 页面标题与副标题
    "预览 · 时间轴 · 校对导出": ("Preview · Timeline · Proofread & Export", "プレビュー · タイムライン · 校正・書き出し", "미리보기 · 타임라인 · 교정·내보내기", "Vista previa · Línea de tiempo · Corrección", "Просмотр · Таймлайн · Правка и экспорт", "Aperçu · Chronologie · Relecture", "Vorschau · Zeitleiste · Korrektur"),
    "选择视频，识别语音或硬字幕并翻译": ("Pick a video, recognize speech or hard subtitles, then translate", "動画を選び、音声または焼き込み字幕を認識して翻訳", "동영상을 선택해 음성 또는 하드 자막을 인식하고 번역", "Elige un vídeo, reconoce voz o subtítulos incrustados y traduce", "Выберите видео, распознайте речь или вшитые субтитры и переведите", "Choisissez une vidéo, reconnaissez la parole ou les sous-titres incrustés, puis traduisez", "Video wählen, Sprache oder eingebrannte Untertitel erkennen und übersetzen"),
    "加载视频预览画面，时间轴跳转，逐句校对并手动导出 SRT / ASS": ("Load the video, jump on the timeline, proofread line by line and export SRT / ASS", "動画を読み込み、タイムラインで移動し、1 行ずつ校正して SRT / ASS を書き出す", "동영상을 불러오고 타임라인으로 이동하며 한 줄씩 교정하고 SRT / ASS로 내보내기", "Carga el vídeo, salta en la línea de tiempo, corrige y exporta SRT / ASS", "Загрузите видео, переходите по таймлайну, правьте и экспортируйте SRT / ASS", "Chargez la vidéo, naviguez sur la chronologie, relisez et exportez en SRT / ASS", "Video laden, auf der Zeitleiste springen, Zeile für Zeile korrigieren und SRT / ASS exportieren"),
    "设置模型路径、检测状态、下载模型与运行时": ("Set model paths, check status, download models and runtime", "モデルパスの設定、状態確認、モデルとランタイムのダウンロード", "모델 경로 설정, 상태 확인, 모델 및 런타임 다운로드", "Configura rutas, comprueba el estado y descarga modelos y runtime", "Настройка путей, проверка состояния, загрузка моделей и среды выполнения", "Configurer les chemins, vérifier l'état, télécharger modèles et runtime", "Modellpfade setzen, Status prüfen, Modelle & Runtime laden"),
    "完整处理日志，出错时先看这里": ("Full processing log — check here first when something fails", "処理ログ全文。エラー時はまずここを確認", "전체 처리 로그 — 오류가 나면 여기를 먼저 확인", "Registro completo del proceso; míralo primero si algo falla", "Полный журнал обработки — при ошибках смотрите сюда", "Journal complet du traitement — à consulter en cas d'erreur", "Vollständiges Verarbeitungsprotokoll – bei Fehlern zuerst hier nachsehen"),
    "主题配色、界面字体、看板娘与桌面萌宠、光标和卡片布局，全部可保存": ("Theme, fonts, mascot & desktop pet, cursor and card layout — all saved", "テーマ、フォント、マスコット＆デスクトップペット、カーソル、カード配置（すべて保存可）", "테마, 글꼴, 마스코트·데스크톱 펫, 커서, 카드 배치 — 모두 저장됨", "Tema, fuentes, mascota y mascota de escritorio, cursor y diseño; todo se guarda", "Тема, шрифты, маскот и питомец, курсор и раскладка карточек — всё сохраняется", "Thème, polices, mascotte et compagnon de bureau, curseur et mise en page — tout est enregistré", "Design, Schriften, Maskottchen & Desktop-Begleiter, Cursor und Kartenlayout – alles wird gespeichert"),
    "版本、作者、项目链接与赞助": ("Version, author, project links and support", "バージョン、作者、プロジェクトリンク、支援", "버전, 제작자, 프로젝트 링크 및 후원", "Versión, autor, enlaces del proyecto y apoyo", "Версия, автор, ссылки на проект и поддержка", "Version, auteur, liens du projet et soutien", "Version, Autor, Projektlinks und Unterstützung"),
    # 主要卡片 / 按钮
    "1. 选择视频或文件夹": ("1. Choose a video or folder", "1. 動画またはフォルダーを選択", "1. 동영상 또는 폴더 선택", "1. Elige un vídeo o carpeta", "1. Выберите видео или папку", "1. Choisir une vidéo ou un dossier", "1. Video oder Ordner wählen"),
    "支持 MP4 / MKV / AVI / MOV / WEBM 等；也可以直接把路径粘贴到输入框": ("Supports MP4 / MKV / AVI / MOV / WEBM etc.; you can also paste a path into the box", "MP4 / MKV / AVI / MOV / WEBM などに対応。パスを直接貼り付けても OK", "MP4 / MKV / AVI / MOV / WEBM 등 지원. 경로를 직접 붙여넣어도 됩니다", "Compatible con MP4 / MKV / AVI / MOV / WEBM; también puedes pegar una ruta", "Поддерживаются MP4 / MKV / AVI / MOV / WEBM; путь можно вставить в поле", "Compatible MP4 / MKV / AVI / MOV / WEBM ; vous pouvez aussi coller un chemin", "Unterstützt MP4 / MKV / AVI / MOV / WEBM; Pfad kann auch eingefügt werden"),
    "2. 处理模式": ("2. Processing mode", "2. 処理モード", "2. 처리 모드", "2. Modo de procesamiento", "2. Режим обработки", "2. Mode de traitement", "2. Verarbeitungsmodus"),
    "3. 识别与输出选项": ("3. Recognition & output options", "3. 認識と出力オプション", "3. 인식 및 출력 옵션", "3. Opciones de reconocimiento y salida", "3. Параметры распознавания и вывода", "3. Options de reconnaissance et de sortie", "3. Erkennungs- & Ausgabeoptionen"),
    "按歌曲 / OP / ED 处理": ("Process songs / OP / ED", "曲・OP・ED として処理", "노래 / OP / ED로 처리", "Procesar canciones / OP / ED", "Обрабатывать песни / OP / ED", "Traiter les chansons / OP / ED", "Songs / OP / ED mitverarbeiten"),
    "强制重跑（忽略已完成标记）": ("Force re-run (ignore done markers)", "強制再実行（完了マークを無視）", "강제 재실행 (완료 표시 무시)", "Forzar reejecución (ignorar marcas)", "Принудительный повторный запуск", "Forcer la réexécution", "Erneut erzwingen (Erledigt-Marken ignorieren)"),
    "C2 最快，MOSS 最准，MOSS 快速兼顾速度与质量。": ("C2 is fastest, MOSS is most accurate, MOSS Fast balances speed and quality.", "C2 は最速、MOSS は最高精度、MOSS 高速は速度と品質の両立。", "C2는 가장 빠르고, MOSS는 가장 정확하며, MOSS 빠름은 속도와 품질의 균형을 맞춥니다.", "C2 es el más rápido, MOSS el más preciso y MOSS Fast equilibra velocidad y calidad.", "C2 — самый быстрый, MOSS — самый точный, MOSS Fast — баланс скорости и качества.", "C2 est le plus rapide, MOSS le plus précis, MOSS Fast équilibre vitesse et qualité.", "C2 ist am schnellsten, MOSS am genauesten, MOSS Schnell verbindet Tempo und Qualität."),
    "选择视频": ("Choose Video", "動画を選択", "동영상 선택", "Elegir vídeo", "Выбрать видео", "Choisir une vidéo", "Video auswählen"),
    "选择视频所在文件夹": ("Choose the folder containing the video", "動画のあるフォルダーを選択", "동영상이 있는 폴더 선택", "Elegir la carpeta del vídeo", "Выбрать папку с видео", "Choisir le dossier de la vidéo", "Ordner mit dem Video auswählen"),
    "选择视频…": ("Choose Video…", "動画を選択…", "동영상 선택…", "Elegir vídeo…", "Выбрать видео…", "Choisir une vidéo…", "Video auswählen…"),
    "选择视频文件夹…": ("Choose Video Folder…", "動画フォルダーを選択…", "동영상 폴더 선택…", "Elegir carpeta de vídeos…", "Выбрать папку с видео…", "Choisir un dossier de vidéos…", "Videoordner auswählen…"),
    "开始生成字幕": ("Start Generating Subtitles", "字幕生成を開始", "자막 생성 시작", "Iniciar generación de subtítulos", "Начать создание субтитров", "Lancer la génération des sous-titres", "Untertitel-Erzeugung starten"),
    "■  停止": ("■  Stop", "■  停止", "■  중지", "■  Detener", "■  Стоп", "■  Arrêter", "■  Stopp"),
    "停止": ("Stop", "停止", "중지", "Detener", "Остановить", "Arrêter", "Stopp"),
    "▶ 播放": ("▶ Play", "▶ 再生", "▶ 재생", "▶ Reproducir", "▶ Воспроизвести", "▶ Lecture", "▶ Abspielen"),
    "⏸ 暂停": ("⏸ Pause", "⏸ 一時停止", "⏸ 일시정지", "⏸ Pausar", "⏸ Пауза", "⏸ Pause", "⏸ Pause"),
    "有声": ("Sound On", "音声あり", "소리 켜짐", "Con sonido", "Со звуком", "Son activé", "Ton an"),
    "静音": ("Muted", "ミュート", "음소거", "Silenciado", "Без звука", "Muet", "Stumm"),
    "播放视频": ("Play Video", "動画を再生", "동영상 재생", "Reproducir vídeo", "Воспроизвести видео", "Lire la vidéo", "Video abspielen"),
    "视频预览": ("Video Preview", "動画プレビュー", "동영상 미리보기", "Vista previa del vídeo", "Предпросмотр видео", "Aperçu vidéo", "Videovorschau"),
    "适应": ("Fit", "全体表示", "맞춤", "Ajustar", "По размеру", "Ajuster", "Anpassen"),
    "波形 · 字幕段 · 红线为播放头，点击或拖动跳转": ("Waveform · subtitle blocks · red line is the playhead — click or drag to seek", "波形・字幕ブロック・赤線が再生位置。クリックまたはドラッグで移動", "파형·자막 구간·빨간 선이 재생 위치. 클릭하거나 드래그해 이동", "Forma de onda · bloques de subtítulos · la línea roja es el cursor; haz clic o arrastra", "Волна · блоки субтитров · красная линия — позиция; кликните или перетащите", "Forme d'onde · blocs de sous-titres · la ligne rouge est la tête de lecture ; cliquez ou glissez", "Wellenform · Untertitelblöcke · rote Linie ist der Abspielkopf – klicken oder ziehen"),
    "快捷操作": ("Quick Actions", "クイック操作", "빠른 작업", "Acciones rápidas", "Быстрые действия", "Actions rapides", "Schnellaktionen"),
    "手动校对": ("Manual Proofreading", "手動校正", "수동 교정", "Corrección manual", "Ручная правка", "Relecture manuelle", "Manuelle Korrektur"),
    "开始": ("Start", "開始", "시작", "Inicio", "Начало", "Début", "Start"),
    "结束": ("End", "終了", "종료", "Fin", "Конец", "Fin", "Ende"),
    "应用修改": ("Apply", "変更を適用", "수정 적용", "Aplicar cambios", "Применить", "Appliquer", "Übernehmen"),
    "新增": ("Add", "追加", "추가", "Añadir", "Добавить", "Ajouter", "Hinzufügen"),
    "删除": ("Delete", "削除", "삭제", "Eliminar", "Удалить", "Supprimer", "Löschen"),
    "复制文本": ("Copy Text", "テキストをコピー", "텍스트 복사", "Copiar texto", "Копировать текст", "Copier le texte", "Text kopieren"),
    "搜索": ("Search", "検索", "검색", "Buscar", "Поиск", "Rechercher", "Suchen"),
    "导出写入新文件": ("Export writes a new file", "書き出しは新しいファイルに保存", "내보내기는 새 파일로 저장", "Exportar crea un archivo nuevo", "Экспорт создаёт новый файл", "L'export crée un nouveau fichier", "Export schreibt eine neue Datei"),
    "打开字幕文件…": ("Open Subtitle File…", "字幕ファイルを開く…", "자막 파일 열기…", "Abrir archivo de subtítulos…", "Открыть файл субтитров…", "Ouvrir un fichier de sous-titres…", "Untertiteldatei öffnen…"),
    "模型路径": ("Model Paths", "モデルパス", "모델 경로", "Rutas de modelos", "Пути к моделям", "Chemins des modèles", "Modellpfade"),
    "所有入口共用配置，默认跟随项目目录": ("Shared by all entry points; defaults to the project folder", "すべての入口で共通設定。既定はプロジェクトフォルダー", "모든 진입점이 공유; 기본값은 프로젝트 폴더", "Compartido por todas las entradas; por defecto la carpeta del proyecto", "Общая конфигурация; по умолчанию папка проекта", "Partagé par tous les points d'entrée ; par défaut le dossier du projet", "Von allen Einstiegen geteilt; Standard ist der Projektordner"),
    "模型状态": ("Model Status", "モデル状態", "모델 상태", "Estado de modelos", "Состояние моделей", "État des modèles", "Modellstatus"),
    "绿色=就绪，红色=缺失；当前有效路径随设置实时更新": ("Green = ready, red = missing; effective paths update live", "緑＝準備完了、赤＝不足。有効パスは設定に応じて即時更新", "초록=준비됨, 빨강=없음; 유효 경로는 설정에 따라 실시간 갱신", "Verde = listo, rojo = falta; las rutas se actualizan en vivo", "Зелёный = готово, красный = отсутствует; пути обновляются сразу", "Vert = prêt, rouge = manquant ; les chemins se mettent à jour en direct", "Grün = bereit, Rot = fehlt; Pfade werden sofort aktualisiert"),
    "安装模型与运行时": ("Install Models & Runtime", "モデルとランタイムのインストール", "모델 및 런타임 설치", "Instalar modelos y runtime", "Установка моделей и среды", "Installer modèles et runtime", "Modelle & Runtime installieren"),
    "按需勾选，支持断点续传": ("Tick what you need; resumable downloads", "必要なものを選択。レジューム対応", "필요한 항목 선택; 이어받기 지원", "Marca lo que necesites; descargas reanudables", "Отметьте нужное; загрузка с возобновлением", "Cochez ce dont vous avez besoin ; téléchargements reprenables", "Auswählen; Downloads sind fortsetzbar"),
    "开始下载": ("Start Download", "ダウンロード開始", "다운로드 시작", "Iniciar descarga", "Начать загрузку", "Démarrer le téléchargement", "Download starten"),
    "停止下载": ("Stop Download", "ダウンロード停止", "다운로드 중지", "Detener descarga", "Остановить загрузку", "Arrêter le téléchargement", "Download stoppen"),
    "下载建议": ("Download Tips", "ダウンロードのヒント", "다운로드 팁", "Consejos de descarga", "Советы по загрузке", "Conseils de téléchargement", "Download-Tipps"),
    "下载源": ("Download Source", "ダウンロード元", "다운로드 소스", "Fuente de descarga", "Источник загрузки", "Source de téléchargement", "Download-Quelle"),
    "刷新": ("Refresh", "更新", "새로고침", "Actualizar", "Обновить", "Actualiser", "Aktualisieren"),
    "保存路径": ("Save Paths", "パスを保存", "경로 저장", "Guardar rutas", "Сохранить пути", "Enregistrer les chemins", "Pfade speichern"),
    "重新检测": ("Re-check", "再検出", "다시 검사", "Volver a comprobar", "Проверить снова", "Revérifier", "Erneut prüfen"),
    "打开模型说明": ("Model Guide", "モデルガイド", "모델 안내", "Guía de modelos", "Руководство по моделям", "Guide des modèles", "Modell-Anleitung"),
    "终端运行完整检查": ("Run Full Check", "完全チェックを実行", "전체 검사 실행", "Ejecutar comprobación completa", "Полная проверка", "Vérification complète", "Vollständige Prüfung"),
    "浏览…": ("Browse…", "参照…", "찾아보기…", "Examinar…", "Обзор…", "Parcourir…", "Durchsuchen…"),
    "自动：使用项目内模型目录": ("Auto: use the project's model folder", "自動：プロジェクト内のモデルフォルダーを使用", "자동: 프로젝트 내 모델 폴더 사용", "Automático: carpeta de modelos del proyecto", "Авто: папка моделей проекта", "Auto : dossier de modèles du projet", "Automatisch: Modellordner im Projekt"),
    "手动：使用已有模型目录": ("Manual: use an existing model folder", "手動：既存のモデルフォルダーを使用", "수동: 기존 모델 폴더 사용", "Manual: usar una carpeta existente", "Вручную: указанная папка моделей", "Manuel : utiliser un dossier existant", "Manuell: vorhandenen Modellordner nutzen"),
    "界面主题（8 套）": ("Theme (8 presets)", "テーマ（8 種類）", "테마 (8종)", "Tema (8 opciones)", "Тема (8 вариантов)", "Thème (8 préréglages)", "Design (8 Varianten)"),
    "选择即生效并自动保存": ("Applies instantly and saves automatically", "選択すると即時反映・自動保存", "선택 즉시 적용 및 자동 저장", "Se aplica al instante y se guarda solo", "Применяется сразу и сохраняется автоматически", "Appliqué immédiatement et enregistré automatiquement", "Sofort angewendet und automatisch gespeichert"),
    "界面字体与字号": ("Font & Size", "フォントと文字サイズ", "글꼴 및 크기", "Fuente y tamaño", "Шрифт и размер", "Police et taille", "Schrift & Größe"),
    "界面字体": ("Font", "フォント", "글꼴", "Fuente", "Шрифт", "Police", "Schrift"),
    "字号": ("Size", "文字サイズ", "크기", "Tamaño", "Размер", "Taille", "Größe"),
    "看板娘、桌面萌宠与鼠标光标": ("Mascot, Desktop Pet & Cursor", "マスコット・デスクトップペット・カーソル", "마스코트·데스크톱 펫·커서", "Mascota, mascota de escritorio y cursor", "Маскот, питомец и курсор", "Mascotte, compagnon de bureau et curseur", "Maskottchen, Desktop-Begleiter & Cursor"),
    "显示看板娘": ("Show mascot", "マスコットを表示", "마스코트 표시", "Mostrar mascota", "Показывать маскота", "Afficher la mascotte", "Maskottchen anzeigen"),
    "启用桌面萌宠（左键摸头、按住拖动拎起）": ("Enable desktop pet (click to pat, drag to pick up)", "デスクトップペットを有効化（左クリックでなでる、ドラッグで持ち上げ）", "데스크톱 펫 사용 (왼쪽 클릭: 쓰다듬기, 드래그: 들어올리기)", "Activar mascota de escritorio (clic para acariciar, arrastrar para levantar)", "Включить питомца (клик — погладить, перетаскивание — поднять)", "Activer le compagnon de bureau (clic pour caresser, glisser pour soulever)", "Desktop-Begleiter aktivieren (Klick = streicheln, Ziehen = hochheben)"),
    "自动散步 / 打盹": ("Auto walk / nap", "自動散歩 / 昼寝", "자동 산책 / 낮잠", "Paseo automático / siesta", "Автопрогулка / сон", "Promenade auto / sieste", "Auto-Spaziergang / Nickerchen"),
    "互动音效": ("Interaction sounds", "操作効果音", "상호작용 효과음", "Sonidos de interacción", "Звуки взаимодействия", "Sons d'interaction", "Interaktionsgeräusche"),
    "桌宠大小": ("Pet size", "ペットのサイズ", "펫 크기", "Tamaño de mascota", "Размер питомца", "Taille du compagnon", "Begleiter-Größe"),
    "小": ("Small", "小", "작게", "Pequeño", "Маленький", "Petit", "Klein"),
    "中": ("Medium", "中", "보통", "Mediano", "Средний", "Moyen", "Mittel"),
    "大": ("Large", "大", "크게", "Grande", "Большой", "Grand", "Groß"),
    "启用金色光标与手型交互": ("Golden cursor & hand pointer", "金色カーソルと手形ポインター", "금색 커서 및 손가락 포인터", "Cursor dorado y puntero de mano", "Золотой курсор и указатель-рука", "Curseur doré et pointeur en main", "Goldener Cursor & Handzeiger"),
    "工作区布局": ("Workspace Layout", "ワークスペース配置", "작업 공간 배치", "Diseño del espacio de trabajo", "Макет рабочей области", "Mise en page de l'espace de travail", "Arbeitsbereichs-Layout"),
    "布局预设": ("Layout preset", "配置プリセット", "배치 프리셋", "Preajuste de diseño", "Шаблон макета", "Préréglage de mise en page", "Layout-Voreinstellung"),
    "预览区分栏": ("Preview split", "プレビュー分割", "미리보기 분할", "División de vista previa", "Разделитель просмотра", "Séparation de l'aperçu", "Vorschau-Teilung"),
    "显示侧边导航栏": ("Show sidebar", "サイドバーを表示", "사이드바 표시", "Mostrar barra lateral", "Показывать боковую панель", "Afficher la barre latérale", "Seitenleiste anzeigen"),
    "显示预览页快捷键卡片": ("Show shortcut card", "ショートカットカードを表示", "단축키 카드 표시", "Mostrar tarjeta de atajos", "Показывать карточку клавиш", "Afficher la carte des raccourcis", "Tastenkürzel-Karte anzeigen"),
    "应用布局": ("Apply Layout", "配置を適用", "배치 적용", "Aplicar diseño", "Применить макет", "Appliquer", "Layout anwenden"),
    "保存并重启界面": ("Save & Restart", "保存して再起動", "저장 및 재시작", "Guardar y reiniciar", "Сохранить и перезапустить", "Enregistrer et redémarrer", "Speichern & neu starten"),
    "恢复默认外观": ("Reset Appearance", "外観をリセット", "외관 초기화", "Restablecer apariencia", "Сбросить оформление", "Réinitialiser l'apparence", "Darstellung zurücksetzen"),
    "打开配置文件 config.json": ("Open config.json", "config.json を開く", "config.json 열기", "Abrir config.json", "Открыть config.json", "Ouvrir config.json", "config.json öffnen"),
    "作者": ("Author", "作者", "제작자", "Autor", "Автор", "Auteur", "Autor"),
    "链接": ("Links", "リンク", "링크", "Enlaces", "Ссылки", "Liens", "Links"),
    "☕ 赞助支持": ("☕ Support", "☕ 支援する", "☕ 후원하기", "☕ Apoyar", "☕ Поддержать", "☕ Soutenir", "☕ Unterstützen"),
    "如果帮到了您，完全自愿": ("Completely optional — only if it helped you", "お役に立てたなら、完全に任意です", "도움이 되었다면, 전적으로 자발적입니다", "Totalmente opcional, solo si te ayudó", "Совершенно добровольно — если помогло", "Totalement facultatif — seulement si cela vous a aidé", "Völlig freiwillig – nur wenn es geholfen hat"),
    "感谢支持": ("Thank you!", "ご支援ありがとうございます", "후원해 주셔서 감사합니다", "¡Gracias!", "Спасибо за поддержку!", "Merci pour votre soutien !", "Vielen Dank!"),
    "复制日志": ("Copy Log", "ログをコピー", "로그 복사", "Copiar registro", "Копировать журнал", "Copier le journal", "Protokoll kopieren"),
    "清空日志": ("Clear Log", "ログをクリア", "로그 지우기", "Borrar registro", "Очистить журнал", "Effacer le journal", "Protokoll leeren"),
    "安装右键菜单": ("Install Context Menu", "右クリックメニューをインストール", "마우스 오른쪽 메뉴 설치", "Instalar menú contextual", "Установить контекстное меню", "Installer le menu contextuel", "Kontextmenü installieren"),
    "看板娘 · 艾莉西亚": ("Mascot · Alicia", "マスコット · アリシア", "마스코트 · 알리시아", "Mascota · Alicia", "Маскот · Алисия", "Mascotte · Alicia", "Maskottchen · Alicia"),
    "支付宝收款码": ("Alipay QR code", "Alipay 支払いコード", "Alipay 결제 QR", "Código QR de Alipay", "QR-код Alipay", "Code QR Alipay", "Alipay-QR-Code"),
    "从左到右：待机 · 开心 · 摸头 · 丧气 · 被拎起 · 打盹（全部透明底动态帧）": ("Left to right: idle · happy · pat · sad · picked up · napping (all animated transparent frames)", "左から：待機・ご機嫌・なでられ・しょんぼり・持ち上げ・うたた寝（すべて透過のアニメーションフレーム）", "왼쪽부터: 대기 · 기쁨 · 쓰다듬기 · 시무룩 · 들어올림 · 졸기 (모두 투명 배경 애니메이션)", "De izquierda a derecha: espera · feliz · caricias · triste · levantada · siesta (todo con fondo transparente)", "Слева направо: ожидание · радость · погладили · грусть · подняли · сон (прозрачный фон)", "De gauche à droite : attente · joie · caresses · tristesse · soulevée · sieste (toutes transparentes)", "Von links: Leerlauf · Freude · Streicheln · Traurig · Hochgehoben · Nickerchen (alles transparent)"),
    "右键桌宠：摸头、切换表情、开关自动走动/音效、调大小、隐藏。滚轮也可快速调大小。": ("Right-click the pet: pat, switch mood, toggle auto-walk/sound, resize, hide. Mouse wheel also resizes.", "ペットを右クリック：なでる、表情切替、自動散歩/音效の切替、サイズ変更、非表示。ホイールでもサイズ変更可。", "펫을 오른쪽 클릭: 쓰다듬기, 표정 전환, 자동 산책/효과음 토글, 크기 조절, 숨기기. 휠로도 크기 조절 가능.", "Clic derecho en la mascota: acariciar, cambiar ánimo, activar paseo/sonido, tamaño, ocultar. La rueda también cambia el tamaño.", "Правый клик по питомцу: погладить, сменить настроение, автопрогулка/звук, размер, скрыть. Колесо тоже меняет размер.", "Clic droit sur le compagnon : caresser, changer d'humeur, promenade/son, taille, masquer. La molette change aussi la taille.", "Rechtsklick auf den Begleiter: streicheln, Stimmung, Auto-Spaziergang/Ton, Größe, ausblenden. Mausrad ändert ebenfalls die Größe."),
    # 桌宠气泡 / 右键菜单
    "主人，我来啦～": ("I'm here, master~", "ご主人様、来ました～", "주인님, 왔어요~", "¡Ya estoy aquí, amo~!", "Я здесь, хозяин~", "Je suis là, maître~", "Ich bin da, Meister~"),
    "摸摸头": ("Pat Head", "なでなで", "쓰다듬기", "Acariciar", "Погладить", "Câliner", "Streicheln"),
    "表情": ("Mood", "表情", "표정", "Ánimo", "Настроение", "Humeur", "Stimmung"),
    "待机": ("Idle", "待機", "대기", "En espera", "Ожидание", "Repos", "Leerlauf"),
    "开心": ("Happy", "ご機嫌", "기쁨", "Feliz", "Радость", "Joyeux", "Fröhlich"),
    "丧气": ("Sad", "しょんぼり", "시무룩", "Triste", "Грусть", "Triste", "Traurig"),
    "工作中": ("Working", "作業中", "작업 중", "Trabajando", "Работает", "Au travail", "Arbeitet"),
    "打盹": ("Napping", "うたた寝", "졸기", "Durmiendo", "Спит", "Sieste", "Nickerchen"),
    "自动走动 / 打盹": ("Auto walk / nap", "自動散歩 / 昼寝", "자동 산책 / 낮잠", "Paseo / siesta automáticos", "Автопрогулка / сон", "Promenade / sieste auto", "Auto-Spaziergang / Nickerchen"),
    "大小": ("Size", "サイズ", "크기", "Tamaño", "Размер", "Taille", "Größe"),
    "隐藏桌面萌宠": ("Hide Desktop Pet", "デスクトップペットを隠す", "데스크톱 펫 숨기기", "Ocultar mascota", "Скрыть питомца", "Masquer le compagnon", "Begleiter ausblenden"),
    "退出 KoeSub": ("Quit KoeSub", "KoeSub を終了", "KoeSub 종료", "Salir de KoeSub", "Выйти из KoeSub", "Quitter KoeSub", "KoeSub beenden"),
    "选好啦！可以开始了～": ("Picked! Let's start~", "選んだよ！始めよう～", "골랐어요! 시작해요~", "¡Elegido! Empecemos~", "Выбрано! Начинаем~", "C'est choisi ! On commence~", "Ausgewählt! Los geht's~"),
}

for _s in ("字幕与 OCR 工作台",):
    pass

_EN: dict[str, str] = {}
_JA: dict[str, str] = {}
_KO: dict[str, str] = {}
_ES: dict[str, str] = {}
_RU: dict[str, str] = {}
_FR: dict[str, str] = {}
_DE: dict[str, str] = {}
for _k, _v in _COMMON.items():
    _EN[_k], _JA[_k], _KO[_k], _ES[_k], _RU[_k], _FR[_k], _DE[_k] = _v

# 追加：只在 en / ja / ko 里保留的条目（片段更细）
_EN.update({
    "语言": "Language",
    "界面语言": "Interface language",
    "● 就绪": "● Ready",
    "共 {n} 条": "{n} cues",
    "字幕文本": "Subtitle text",
    "时间": "Time",
    "文本": "Text",
    "序号": "No.",
    "搜索字幕文本…": "Search subtitle text…",
    "打开视频文件": "Open video file",
    "时间格式不正确。示例：00:00:01.234 或 1.5（秒）": "Invalid time format. Examples: 00:00:01.234 or 1.5 (seconds)",
    "结束时间必须大于开始时间。": "End time must be greater than start time.",
    "请先在右侧列表选中要校对的一句。": "Select a cue in the list first.",
    "没有可导出的字幕，请先生成或打开字幕文件。": "No subtitles to export. Generate or open a subtitle file first.",
    "确认删除": "Confirm delete",
    "已删除这一句": "Cue deleted",
    "已新增一句": "Cue added",
})
_JA.update({
    "语言": "言語",
    "界面语言": "表示言語",
    "● 就绪": "● 準備完了",
    "字幕文本": "字幕テキスト",
    "时间": "時間",
    "文本": "テキスト",
    "序号": "番号",
    "搜索字幕文本…": "字幕テキストを検索…",
    "时间格式不正确。示例：00:00:01.234 或 1.5（秒）": "時刻形式が正しくありません。例：00:00:01.234 または 1.5（秒）",
    "结束时间必须大于开始时间。": "終了時間は開始時間より後にしてください。",
    "没有可导出的字幕，请先生成或打开字幕文件。": "書き出す字幕がありません。先に生成するか字幕ファイルを開いてください。",
})
_KO.update({
    "语言": "언어",
    "界面语言": "인터페이스 언어",
    "● 就绪": "● 준비됨",
    "字幕文本": "자막 텍스트",
    "时间": "시간",
    "文本": "텍스트",
    "序号": "번호",
    "搜索字幕文本…": "자막 텍스트 검색…",
    "没有可导出的字幕，请先生成或打开字幕文件。": "내보낼 자막이 없습니다. 먼저 생성하거나 자막 파일을 여세요.",
})

TR = {"en": _EN, "ja": _JA, "ko": _KO, "es": _ES, "ru": _RU, "fr": _FR, "de": _DE}

# ---- 桌宠气泡短语（TALK） ----
_TALK_EN = {
    "主人，我来啦～": "I'm here, master~",
    "KoeSub 已就绪～": "KoeSub is ready~",
    "嘿嘿…好舒服～": "Hehe… so nice~",
    "再摸一下嘛～": "One more pat~",
    "唔…好痒呀～": "Mmm… that tickles~",
    "最喜欢被摸头了～": "I love head pats the most~",
    "哇！放我下来～": "Whoa! Put me down~",
    "诶诶诶？！": "Wha—what?!",
    "要掉下去啦！": "I'm gonna fall!",
    "稳稳落地！": "Landed safely!",
    "站好啦～": "Standing again~",
    "呜…头好晕…": "Ugh… dizzy…",
    "下次轻一点嘛…": "Be gentler next time…",
    "搞定啦！太棒了！": "Done! Awesome!",
    "成功啦～": "Success~",
    "耶！完成！": "Yay! Finished!",
    "呜…失败了呢…": "Aww… it failed…",
    "别灰心，看看日志吧": "Don't give up, check the log",
    "开始认真工作啦～": "Starting serious work~",
    "交给我吧！": "Leave it to me!",
    "下载模型中，稍等哦～": "Downloading models, hang on~",
    "模型下载好啦！": "Models downloaded!",
    "下载没成功…看看日志吧": "Download failed… check the log",
    "字幕导出完成～": "Subtitles exported~",
    "字幕出来啦，一起校对～": "Subtitles are out — let's proofread~",
    "唔…我醒啦！": "Mmm… I'm awake!",
    "诶，叫我吗？": "Huh, calling me?",
    "Zzz…": "Zzz…",
    "嗯？怎么啦～": "Hm? What's up~",
    "戳我干嘛呀～": "Why poke me~",
    "这一句保存好啦～": "Line saved~",
    "出去溜达一圈～": "Going for a stroll~",
    "走走走～": "Off we go~",
    "爬上去看看～": "Climbing up to see~",
    "嘿咻、嘿咻…": "Heave-ho…",
    "跳下去咯！": "Jumping down!",
    "嘿——跳！": "Hey — jump!",
}
_TALK_JA = {
    "主人，我来啦～": "ご主人様、来ました～",
    "KoeSub 已就绪～": "KoeSub 準備完了～",
    "嘿嘿…好舒服～": "えへへ…気持ちいい～",
    "再摸一下嘛～": "もう一回なでて～",
    "唔…好痒呀～": "う…くすぐったい～",
    "最喜欢被摸头了～": "なでなで大好き～",
    "哇！放我下来～": "わっ！下ろして～",
    "诶诶诶？！": "えええ？！",
    "要掉下去啦！": "落ちちゃう！",
    "稳稳落地！": "無事着地！",
    "站好啦～": "立て直したよ～",
    "呜…头好晕…": "うぅ…目が回る…",
    "下次轻一点嘛…": "次は優しくしてね…",
    "搞定啦！太棒了！": "できた！すごい！",
    "成功啦～": "成功したよ～",
    "耶！完成！": "やった！完了！",
    "呜…失败了呢…": "うぅ…失敗しちゃった…",
    "别灰心，看看日志吧": "落ち込まないで、ログを見よう",
    "开始认真工作啦～": "お仕事始めるよ～",
    "交给我吧！": "任せて！",
    "下载模型中，稍等哦～": "モデルをダウンロード中～",
    "模型下载好啦！": "モデルのダウンロード完了！",
    "下载没成功…看看日志吧": "ダウンロード失敗…ログを見てね",
    "字幕导出完成～": "字幕の書き出し完了～",
    "字幕出来啦，一起校对～": "字幕ができたよ、一緒に校正しよう～",
    "唔…我醒啦！": "う…起きたよ！",
    "诶，叫我吗？": "え、呼んだ？",
    "Zzz…": "Zzz…",
    "嗯？怎么啦～": "ん？どうしたの～",
    "戳我干嘛呀～": "つつかないでよ～",
    "这一句保存好啦～": "この行を保存したよ～",
    "出去溜达一圈～": "お散歩してくるね～",
    "走走走～": "てくてく～",
    "爬上去看看～": "上ってみるね～",
    "嘿咻、嘿咻…": "よいしょ、よいしょ…",
    "跳下去咯！": "飛び降りるよ！",
    "嘿——跳！": "せーの、ジャンプ！",
}
_TALK_KO = {
    "主人，我来啦～": "주인님, 왔어요~",
    "KoeSub 已就绪～": "KoeSub 준비 완료~",
    "嘿嘿…好舒服～": "헤헤… 기분 좋아~",
    "再摸一下嘛～": "한 번 더 쓰다듬어 줘~",
    "唔…好痒呀～": "으… 간지러워~",
    "最喜欢被摸头了～": "머리 쓰다듬는 게 제일 좋아~",
    "哇！放我下来～": "앗! 내려줘~",
    "诶诶诶？！": "어어어?!",
    "要掉下去啦！": "떨어져!",
    "稳稳落地！": "안전 착지!",
    "站好啦～": "다시 섰어요~",
    "呜…头好晕…": "으… 어지러워…",
    "下次轻一点嘛…": "다음엔 살살 해줘…",
    "搞定啦！太棒了！": "해냈다! 최고야!",
    "成功啦～": "성공했어요~",
    "耶！完成！": "예이! 완료!",
    "呜…失败了呢…": "으… 실패했어요…",
    "别灰心，看看日志吧": "기운 내요, 로그를 봐요",
    "开始认真工作啦～": "본격적으로 일 시작~",
    "交给我吧！": "맡겨 주세요!",
    "下载模型中，稍等哦～": "모델 다운로드 중이에요~",
    "模型下载好啦！": "모델 다운로드 완료!",
    "下载没成功…看看日志吧": "다운로드 실패… 로그를 봐요",
    "字幕导出完成～": "자막 내보내기 완료~",
    "字幕出来啦，一起校对～": "자막 나왔어요, 같이 교정해요~",
    "唔…我醒啦！": "으… 일어났어요!",
    "诶，叫我吗？": "어, 부른 거예요?",
    "Zzz…": "Zzz…",
    "嗯？怎么啦～": "응? 왜요~",
    "戳我干嘛呀～": "왜 찌르세요~",
    "这一句保存好啦～": "이 문장 저장했어요~",
    "出去溜达一圈～": "산책 다녀올게요~",
    "走走走～": "걸어 걸어~",
    "爬上去看看～": "올라가 볼게요~",
    "嘿咻、嘿咻…": "끙차, 끙차…",
    "跳下去咯！": "뛰어내린다!",
    "嘿——跳！": "하나 — 점프!",
}
_TALK_ES = {
    "主人，我来啦～": "¡Ya estoy aquí, amo~!",
    "摸头": "Acariciar",
    "嘿嘿…好舒服～": "Jeje… qué rico~",
    "再摸一下嘛～": "Otra caricia~",
    "搞定啦！太棒了！": "¡Listo! ¡Genial!",
    "成功啦～": "¡Éxito~!",
    "呜…失败了呢…": "Ay… falló…",
    "开始认真工作啦～": "¡A trabajar en serio~!",
    "交给我吧！": "¡Déjamelo a mí!",
    "字幕出来啦，一起校对～": "¡Ya hay subtítulos, a revisar~!",
    "出去溜达一圈～": "Voy a dar una vuelta~",
    "稳落地！": "¡Aterrizaje suave!",
}
_TALK_RU = {
    "主人，我来啦～": "Я здесь, хозяин~",
    "嘿嘿…好舒服～": "Хе-хе… как приятно~",
    "再摸一下嘛～": "Ещё разочек~",
    "搞定啦！太棒了！": "Готово! Отлично!",
    "成功啦～": "Получилось~",
    "呜…失败了呢…": "Ох… не вышло…",
    "开始认真工作啦～": "Начинаю работать~",
    "交给我吧！": "Положись на меня!",
    "字幕出来啦，一起校对～": "Субтитры готовы, давай проверим~",
    "出去溜达一圈～": "Пойду прогуляюсь~",
}
_TALK_FR = {
    "主人，我来啦～": "Je suis là, maître~",
    "嘿嘿…好舒服～": "Héhé… c'est si bon~",
    "再摸一下嘛～": "Encore une caresse~",
    "搞定啦！太棒了！": "C'est fait ! Super !",
    "成功啦～": "Réussi~",
    "呜…失败了呢…": "Oh… ça a échoué…",
    "开始认真工作啦～": "Je m'y mets sérieusement~",
    "交给我吧！": "Laisse-moi faire !",
    "字幕出来啦，一起校对～": "Les sous-titres sont prêts, relisons~",
    "出去溜达一圈～": "Je vais faire un tour~",
}
_TALK_DE = {
    "主人，我来啦～": "Ich bin da, Meister~",
    "嘿嘿…好舒服～": "Hihi… so schön~",
    "再摸一下嘛～": "Noch einmal streicheln~",
    "搞定啦！太棒了！": "Fertig! Großartig!",
    "成功啦～": "Geschafft~",
    "呜…失败了呢…": "Oh… fehlgeschlagen…",
    "开始认真工作啦～": "Jetzt wird gearbeitet~",
    "交给我吧！": "Überlass das mir!",
    "字幕出来啦，一起校对～": "Untertitel sind da, lass uns prüfen~",
    "出去溜达一圈～": "Ich gehe eine Runde spazieren~",
}
for _d, _extra in ((_EN, _TALK_EN), (_JA, _TALK_JA), (_KO, _TALK_KO), (_ES, _TALK_ES),
                   (_RU, _TALK_RU), (_FR, _TALK_FR), (_DE, _TALK_DE)):
    for _k, _v in _extra.items():
        _d.setdefault(_k, _v)
for _lang, _extra in (("es", {"语言": "Idioma"}), ("ru", {"语言": "Язык"}),
                      ("fr", {"语言": "Langue"}), ("de", {"语言": "Sprache"})):
    TR[_lang].update(_extra)


# ---- NSFW lexicon UI strings (settings card / disclaimer dialog) ----
_NSFW_UI_EXTRA = {'en': {'NSFW 词库（默认隐藏）': 'NSFW Lexicon (Hidden by Default)', '手动勾选并同意免责声明后才显示': 'Visible only after manually opting in and accepting the disclaimer', '启用 NSFW 词库（开启后术语库管理才显示 NSFW 词库分组）': 'Enable NSFW Lexicon (shows the NSFW group in Glossary Management)', 'NSFW 词库默认隐藏。开启后仅用于个人学习与研究，禁止任何违法用途；使用者应自行确认并遵守所在地法律法规。': 'The NSFW lexicon is hidden by default. Once enabled, it is for personal study and research only; any unlawful use is prohibited. Users must verify and comply with the laws of their jurisdiction.', 'NSFW 词库当前已隐藏（默认）。如需显示，请勾选上方选项并阅读、同意免责声明。': 'The NSFW lexicon is currently hidden (default). To show it, tick the option above and read and accept the disclaimer.', '查看免责声明': 'View Disclaimer', '开启前会弹出完整免责声明，必须手动确认同意；取消勾选后 NSFW 词库立即隐藏。': 'A full disclaimer appears before enabling and must be accepted manually; unticking hides the NSFW lexicon immediately.', 'NSFW 词库已开启：仅用于个人学习研究；禁止任何违法用途，使用者自行承担全部责任。': 'NSFW lexicon enabled: for personal study and research only; any unlawful use is prohibited and the user bears full responsibility.', 'NSFW 词库：开启': 'NSFW Lexicon: Enabled', 'NSFW 词库：关闭（默认隐藏）': 'NSFW Lexicon: Off (Hidden by Default)', 'NSFW 词库免责声明与合规提示': 'NSFW Lexicon Notice and Disclaimer', '使用 NSFW 词库前请完整阅读以下免责声明（需阅读满 30 秒后才可同意）': 'Please read the following disclaimer in full before using the NSFW lexicon (consent is available after a 30-second countdown)', '同意并开启': 'Agree and Enable', '取消 / 不同意': 'Cancel / Decline', '关闭': 'Close', '请完整阅读免责声明，倒计时结束后才能点击同意': 'Read the full disclaimer; consent unlocks when the countdown ends', '倒计时结束：请确认已阅读并理解全部条款后再点击「同意并开启」': 'Countdown complete: confirm you have read and understood all terms, then click “Agree and Enable”', '同意并开启（30s）': 'Agree and Enable (30s)'}, 'ja': {'NSFW 词库（默认隐藏）': 'NSFW レキシコン（既定では非表示）', '手动勾选并同意免责声明后才显示': '手動でチェックし免責事項に同意した場合のみ表示されます', '启用 NSFW 词库（开启后术语库管理才显示 NSFW 词库分组）': 'NSFW レキシコンを有効にする（有効にすると用語集管理に NSFW グループが表示されます）', 'NSFW 词库默认隐藏。开启后仅用于个人学习与研究，禁止任何违法用途；使用者应自行确认并遵守所在地法律法规。': 'NSFW レキシコンは既定では非表示です。有効化後は個人の学習・研究目的に限り、違法な利用を禁止します。利用者は所在国の法令を確認・遵守するものとします。', 'NSFW 词库当前已隐藏（默认）。如需显示，请勾选上方选项并阅读、同意免责声明。': 'NSFW レキシコンは現在非表示（既定）です。表示するには上の項目にチェックし、免責事項を読んで同意してください。', '查看免责声明': '免責事項を表示', '开启前会弹出完整免责声明，必须手动确认同意；取消勾选后 NSFW 词库立即隐藏。': '有効化前に完全な免責事項が表示され、手動で同意する必要があります。チェックを外すと NSFW レキシコンは直ちに非表示になります。', 'NSFW 词库已开启：仅用于个人学习研究；禁止任何违法用途，使用者自行承担全部责任。': 'NSFW レキシコン有効：個人の学習・研究目的に限ります。違法な利用を禁止し、利用者が全責任を負います。', 'NSFW 词库：开启': 'NSFW レキシコン：有効', 'NSFW 词库：关闭（默认隐藏）': 'NSFW レキシコン：オフ（既定では非表示）', 'NSFW 词库免责声明与合规提示': 'NSFW レキシコン免責事項・コンプライアンス通知', '使用 NSFW 词库前请完整阅读以下免责声明（需阅读满 30 秒后才可同意）': 'NSFW レキシコンを使用する前に、以下の免責事項を最後までお読みください（30 秒のカウントダウン後に同意できます）', '同意并开启': '同意して有効化', '取消 / 不同意': 'キャンセル / 同意しない', '关闭': '閉じる', '请完整阅读免责声明，倒计时结束后才能点击同意': '免責事項をよくお読みください。カウントダウン終了後に同意できます', '倒计时结束：请确认已阅读并理解全部条款后再点击「同意并开启」': 'カウントダウン終了：すべての条項を読み理解したことを確認して「同意して有効化」をクリックしてください', '同意并开启（30s）': '同意して有効化（30s）'}, 'ko': {'NSFW 词库（默认隐藏）': 'NSFW 어휘집(기본 숨김)', '手动勾选并同意免责声明后才显示': '수동으로 선택하고 면책 고지에 동의해야 표시됩니다', '启用 NSFW 词库（开启后术语库管理才显示 NSFW 词库分组）': 'NSFW 어휘집 활성화(활성화하면 용어집 관리에 NSFW 그룹 표시)', 'NSFW 词库默认隐藏。开启后仅用于个人学习与研究，禁止任何违法用途；使用者应自行确认并遵守所在地法律法规。': 'NSFW 어휘집은 기본적으로 숨겨져 있습니다. 활성화 후에는 개인 학습·연구 목적으로만 사용해야 하며 불법적 사용을 금지합니다. 사용자는 거주 지역 법령을 확인하고 준수해야 합니다.', 'NSFW 词库当前已隐藏（默认）。如需显示，请勾选上方选项并阅读、同意免责声明。': 'NSFW 어휘집이 현재 숨겨져 있습니다(기본). 표시하려면 위 항목을 선택하고 면책 고지를 읽고 동의하세요.', '查看免责声明': '면책 고지 보기', '开启前会弹出完整免责声明，必须手动确认同意；取消勾选后 NSFW 词库立即隐藏。': '활성화 전에 전체 면책 고지가 표시되며 수동으로 동의해야 합니다. 선택을 해제하면 NSFW 어휘집이 즉시 숨겨집니다.', 'NSFW 词库已开启：仅用于个人学习研究；禁止任何违法用途，使用者自行承担全部责任。': 'NSFW 어휘집 활성화: 개인 학습·연구 목적 전용이며 불법적 사용을 금지하며 모든 책임은 사용자에게 있습니다.', 'NSFW 词库：开启': 'NSFW 어휘집: 활성화', 'NSFW 词库：关闭（默认隐藏）': 'NSFW 어휘집: 꺼짐(기본 숨김)', 'NSFW 词库免责声明与合规提示': 'NSFW 어휘집 면책 고지 및 준법 안내', '使用 NSFW 词库前请完整阅读以下免责声明（需阅读满 30 秒后才可同意）': 'NSFW 어휘집을 사용하기 전에 아래 면책 고지를 끝까지 읽어 주세요(30초 카운트다운 후 동의 가능)', '同意并开启': '동의하고 활성화', '取消 / 不同意': '취소 / 동의 안 함', '关闭': '닫기', '请完整阅读免责声明，倒计时结束后才能点击同意': '면책 고지를 끝까지 읽어 주세요. 카운트다운이 끝나야 동의할 수 있습니다', '倒计时结束：请确认已阅读并理解全部条款后再点击「同意并开启」': '카운트다운 종료: 모든 조항을 읽고 이해했는지 확인한 후 ‘동의하고 활성화’를 클릭하세요', '同意并开启（30s）': '동의하고 활성화(30s)'}, 'es': {'NSFW 词库（默认隐藏）': 'Léxico NSFW (oculto por defecto)', '手动勾选并同意免责声明后才显示': 'Solo visible tras activarlo manualmente y aceptar el aviso legal', '启用 NSFW 词库（开启后术语库管理才显示 NSFW 词库分组）': 'Activar léxico NSFW (muestra el grupo NSFW en Gestión de glosarios)', 'NSFW 词库默认隐藏。开启后仅用于个人学习与研究，禁止任何违法用途；使用者应自行确认并遵守所在地法律法规。': 'El léxico NSFW está oculto por defecto. Una vez activado, es solo para estudio e investigación personal; se prohíbe cualquier uso ilegal. El usuario debe verificar y cumplir la legislación de su jurisdicción.', 'NSFW 词库当前已隐藏（默认）。如需显示，请勾选上方选项并阅读、同意免责声明。': 'El léxico NSFW está oculto actualmente (por defecto). Para mostrarlo, marque la opción superior y lea y acepte el aviso legal.', '查看免责声明': 'Ver aviso legal', '开启前会弹出完整免责声明，必须手动确认同意；取消勾选后 NSFW 词库立即隐藏。': 'Antes de activarlo aparece un aviso legal completo que debe aceptarse manualmente; al desmarcarlo, el léxico NSFW se oculta de inmediato.', 'NSFW 词库已开启：仅用于个人学习研究；禁止任何违法用途，使用者自行承担全部责任。': 'Léxico NSFW activado: solo para estudio e investigación personal; se prohíbe cualquier uso ilegal y el usuario asume toda la responsabilidad.', 'NSFW 词库：开启': 'Léxico NSFW: activado', 'NSFW 词库：关闭（默认隐藏）': 'Léxico NSFW: desactivado (oculto por defecto)', 'NSFW 词库免责声明与合规提示': 'Aviso legal y descargo de responsabilidad del léxico NSFW', '使用 NSFW 词库前请完整阅读以下免责声明（需阅读满 30 秒后才可同意）': 'Lea íntegramente el siguiente aviso legal antes de usar el léxico NSFW (podrá aceptarlo tras una cuenta atrás de 30 segundos)', '同意并开启': 'Aceptar y activar', '取消 / 不同意': 'Cancelar / No acepto', '关闭': 'Cerrar', '请完整阅读免责声明，倒计时结束后才能点击同意': 'Lea todo el aviso legal; la aceptación se habilita al terminar la cuenta atrás', '倒计时结束：请确认已阅读并理解全部条款后再点击「同意并开启」': 'Cuenta atrás finalizada: confirme que ha leído y comprendido todos los términos y pulse «Aceptar y activar»', '同意并开启（30s）': 'Aceptar y activar (30s)'}, 'ru': {'NSFW 词库（默认隐藏）': 'NSFW-лексикон (скрыт по умолчанию)', '手动勾选并同意免责声明后才显示': 'Отображается только после ручного включения и принятия уведомления', '启用 NSFW 词库（开启后术语库管理才显示 NSFW 词库分组）': 'Включить NSFW-лексикон (показывает раздел NSFW в управлении глоссарием)', 'NSFW 词库默认隐藏。开启后仅用于个人学习与研究，禁止任何违法用途；使用者应自行确认并遵守所在地法律法规。': 'NSFW-лексикон по умолчанию скрыт. После включения он предназначен исключительно для личного обучения и исследований; любое незаконное использование запрещено. Пользователь обязан ознакомиться с законодательством своей юрисдикции и соблюдать его.', 'NSFW 词库当前已隐藏（默认）。如需显示，请勾选上方选项并阅读、同意免责声明。': 'NSFW-лексикон сейчас скрыт (по умолчанию). Чтобы показать его, отметьте пункт выше, прочитайте уведомление и примите его.', '查看免责声明': 'Просмотреть уведомление', '开启前会弹出完整免责声明，必须手动确认同意；取消勾选后 NSFW 词库立即隐藏。': 'Перед включением отображается полное уведомление, которое необходимо принять вручную; после снятия флажка NSFW-лексикон немедленно скрывается.', 'NSFW 词库已开启：仅用于个人学习研究；禁止任何违法用途，使用者自行承担全部责任。': 'NSFW-лексикон включён: только для личного обучения и исследований; любое незаконное использование запрещено, вся ответственность лежит на пользователе.', 'NSFW 词库：开启': 'NSFW-лексикон: включён', 'NSFW 词库：关闭（默认隐藏）': 'NSFW-лексикон: выключен (скрыт по умолчанию)', 'NSFW 词库免责声明与合规提示': 'Уведомление и отказ от ответственности за NSFW-лексикон', '使用 NSFW 词库前请完整阅读以下免责声明（需阅读满 30 秒后才可同意）': 'Перед использованием NSFW-лексикона полностью прочитайте приведённое ниже уведомление (подтверждение станет доступно через 30 секунд)', '同意并开启': 'Принять и включить', '取消 / 不同意': 'Отмена / не согласен', '关闭': 'Закрыть', '请完整阅读免责声明，倒计时结束后才能点击同意': 'Прочитайте уведомление полностью; подтверждение станет доступно после окончания отсчёта', '倒计时结束：请确认已阅读并理解全部条款后再点击「同意并开启」': 'Отсчёт завершён: подтвердите, что вы прочитали и поняли все условия, и нажмите «Принять и включить»', '同意并开启（30s）': 'Принять и включить (30s)'}, 'fr': {'NSFW 词库（默认隐藏）': 'Lexique NSFW (masqué par défaut)', '手动勾选并同意免责声明后才显示': "Visible uniquement après activation manuelle et acceptation de l'avertissement", '启用 NSFW 词库（开启后术语库管理才显示 NSFW 词库分组）': 'Activer le lexique NSFW (affiche le groupe NSFW dans la gestion des glossaires)', 'NSFW 词库默认隐藏。开启后仅用于个人学习与研究，禁止任何违法用途；使用者应自行确认并遵守所在地法律法规。': "Le lexique NSFW est masqué par défaut. Une fois activé, il est réservé à l'étude et à la recherche personnelles ; tout usage illégal est interdit. L'utilisateur doit vérifier et respecter la législation de sa juridiction.", 'NSFW 词库当前已隐藏（默认）。如需显示，请勾选上方选项并阅读、同意免责声明。': "Le lexique NSFW est actuellement masqué (par défaut). Pour l'afficher, cochez l'option ci-dessus et lisez puis acceptez l'avertissement.", '查看免责声明': "Voir l'avertissement", '开启前会弹出完整免责声明，必须手动确认同意；取消勾选后 NSFW 词库立即隐藏。': "Un avertissement complet s'affiche avant l'activation et doit être accepté manuellement ; en décochant, le lexique NSFW est immédiatement masqué.", 'NSFW 词库已开启：仅用于个人学习研究；禁止任何违法用途，使用者自行承担全部责任。': "Lexique NSFW activé : réservé à l'étude et à la recherche personnelles ; tout usage illégal est interdit et l'utilisateur assume l'entière responsabilité.", 'NSFW 词库：开启': 'Lexique NSFW : activé', 'NSFW 词库：关闭（默认隐藏）': 'Lexique NSFW : désactivé (masqué par défaut)', 'NSFW 词库免责声明与合规提示': 'Avis et clause de non-responsabilité du lexique NSFW', '使用 NSFW 词库前请完整阅读以下免责声明（需阅读满 30 秒后才可同意）': "Veuillez lire intégralement l'avertissement ci-dessous avant d'utiliser le lexique NSFW (acceptation possible après un compte à rebours de 30 secondes)", '同意并开启': 'Accepter et activer', '取消 / 不同意': 'Annuler / Refuser', '关闭': 'Fermer', '请完整阅读免责声明，倒计时结束后才能点击同意': "Lisez l'avertissement en entier ; l'acceptation est débloquée à la fin du compte à rebours", '倒计时结束：请确认已阅读并理解全部条款后再点击「同意并开启」': 'Compte à rebours terminé : confirmez avoir lu et compris toutes les clauses, puis cliquez sur « Accepter et activer »', '同意并开启（30s）': 'Accepter et activer (30s)'}, 'de': {'NSFW 词库（默认隐藏）': 'NSFW-Lexikon (standardmäßig ausgeblendet)', '手动勾选并同意免责声明后才显示': 'Nur nach manueller Aktivierung und Zustimmung zum Haftungsausschluss sichtbar', '启用 NSFW 词库（开启后术语库管理才显示 NSFW 词库分组）': 'NSFW-Lexikon aktivieren (zeigt die NSFW-Gruppe in der Glossarverwaltung)', 'NSFW 词库默认隐藏。开启后仅用于个人学习与研究，禁止任何违法用途；使用者应自行确认并遵守所在地法律法规。': 'Das NSFW-Lexikon ist standardmäßig ausgeblendet. Nach der Aktivierung dient es ausschließlich dem persönlichen Studium und der Forschung; jede unrechtmäßige Nutzung ist untersagt. Nutzer müssen die Gesetze ihrer Rechtsordnung prüfen und einhalten.', 'NSFW 词库当前已隐藏（默认）。如需显示，请勾选上方选项并阅读、同意免责声明。': 'Das NSFW-Lexikon ist derzeit ausgeblendet (Standard). Zum Anzeigen die obige Option aktivieren und den Haftungsausschluss lesen und akzeptieren.', '查看免责声明': 'Haftungsausschluss anzeigen', '开启前会弹出完整免责声明，必须手动确认同意；取消勾选后 NSFW 词库立即隐藏。': 'Vor dem Aktivieren erscheint ein vollständiger Haftungsausschluss, der manuell bestätigt werden muss; nach dem Deaktivieren wird das NSFW-Lexikon sofort ausgeblendet.', 'NSFW 词库已开启：仅用于个人学习研究；禁止任何违法用途，使用者自行承担全部责任。': 'NSFW-Lexikon aktiviert: nur für persönliches Studium und Forschung; jede unrechtmäßige Nutzung ist untersagt, der Nutzer trägt die volle Verantwortung.', 'NSFW 词库：开启': 'NSFW-Lexikon: aktiviert', 'NSFW 词库：关闭（默认隐藏）': 'NSFW-Lexikon: aus (standardmäßig ausgeblendet)', 'NSFW 词库免责声明与合规提示': 'NSFW-Lexikon: Hinweis und Haftungsausschluss', '使用 NSFW 词库前请完整阅读以下免责声明（需阅读满 30 秒后才可同意）': 'Bitte lesen Sie den folgenden Haftungsausschluss vollständig, bevor Sie das NSFW-Lexikon verwenden (Zustimmung erst nach 30 Sekunden Countdown)', '同意并开启': 'Zustimmen und aktivieren', '取消 / 不同意': 'Abbrechen / Ablehnen', '关闭': 'Schließen', '请完整阅读免责声明，倒计时结束后才能点击同意': 'Bitte den Haftungsausschluss vollständig lesen; die Zustimmung wird nach Ablauf des Countdowns freigeschaltet', '倒计时结束：请确认已阅读并理解全部条款后再点击「同意并开启」': 'Countdown beendet: Bestätigen Sie, dass Sie alle Bedingungen gelesen und verstanden haben, und klicken Sie auf „Zustimmen und aktivieren“', '同意并开启（30s）': 'Zustimmen und aktivieren (30s)'}}
for _l, _d in _NSFW_UI_EXTRA.items():
    TR[_l].update(_d)
TR['en'].update({'主题': 'Theme', '术语库管理': 'Glossary Manager', '视频区': 'Preview area', '字幕工具 ▾': 'Subtitle Tools ▾', '样式编辑器…': 'Style Editor…', '替换…': 'Replace…', '下载缺失项': 'Download Missing', '翻译术语库': 'Translation Glossary', '日语纠错库（识别 / OCR）': 'Japanese Correction Lexicon (ASR / OCR)', 'NSFW 词库（需开启 NSFW 模式）': 'NSFW Lexicon (requires NSFW mode)', '翻译风格与语料': 'Translation Style & Corpus', '番剧 / Bangumi 数据库': 'Anime / Bangumi Database', '自定义词表': 'Custom Word Lists', '＋ 新增条目': '＋ Add Entry', '✎ 编辑': '✎ Edit', '🗑 删除': '🗑 Delete', '💾 保存修改': '💾 Save Changes', '重新加载': 'Reload', '新建词表': 'New Word List', '打开当前文件': 'Open Current File', '打开词表文件夹': 'Open Vocab Folder', '确定': 'OK', '取消': 'Cancel', 'Studio 专业深色': 'Studio Pro Dark', '纯白 White': 'Pure White', '浅色蓝 Light': 'Light Blue', '深色夜 Dark': 'Midnight Dark', '樱花粉 Sakura': 'Sakura Pink', '薄暮紫 Violet': 'Twilight Violet', '森林绿 Forest': 'Forest Green', '暖阳橙 Amber': 'Warm Amber', '标准工作区': 'Standard Workspace', '预览优先': 'Preview First', '校对优先': 'Proofreading First'})

_NSFW_END = {'en': 'Countdown complete: confirm you have read and understood all terms, then click “I Agree” at the bottom', 'ja': 'カウントダウン終了：すべての条項を読み理解したことを確認し、下部の「同意する」をクリックしてください', 'ko': '카운트다운 종료: 모든 조항을 읽고 이해했는지 확인한 후 하단의 ‘동의합니다’를 클릭하세요', 'es': 'Cuenta atrás finalizada: confirme que ha leído y comprendido todos los términos y pulse «Acepto» en la parte inferior', 'ru': 'Отсчёт завершён: подтвердите, что вы прочитали и поняли все условия, и нажмите «Я согласен» внизу', 'fr': "Compte à rebours terminé : confirmez avoir lu et compris toutes les clauses, puis cliquez sur « J'accepte » en bas", 'de': 'Countdown beendet: Bestätigen Sie, dass Sie alle Bedingungen gelesen und verstanden haben, und klicken Sie unten auf „Ich stimme zu“'}
for _l, _v in _NSFW_END.items():
    TR[_l]['倒计时结束：请确认已阅读并理解全部条款后点击底部「我同意」'] = _v
_NSFW_AGREE = {'en': 'I Agree', 'ja': '同意する', 'ko': '동의합니다', 'es': 'Acepto', 'ru': 'Я согласен', 'fr': "J'accepte", 'de': 'Ich stimme zu'}
for _l, _v in _NSFW_AGREE.items():
    TR[_l]['我同意'] = _v
    TR[_l]['请完整阅读免责声明，倒计时结束后才能点击我同意'] = TR[_l]['请完整阅读免责声明，倒计时结束后才能点击同意']


try:
    from koesub_i18n_zh_tw import ZH_TW as _ZH_TW, S2T_PAIRS as _S2T_PAIRS
except Exception:  # 繁体表缺失时退化为不转换
    _ZH_TW = {}
    _S2T_PAIRS = ""

_S2T: dict[str, str] = {}
try:
    if len(_S2T_PAIRS) % 2 == 0:
        _S2T = {_S2T_PAIRS[i]: _S2T_PAIRS[i + 1] for i in range(0, len(_S2T_PAIRS), 2) if _S2T_PAIRS[i] != _S2T_PAIRS[i + 1]}
except Exception:
    _S2T = {}

_current = DEFAULT


def normalize(code: str | None) -> str:
    if not code:
        return DEFAULT
    c = str(code).strip()
    if not c:
        return DEFAULT
    low = c.lower().replace("_", "-")
    if low in _ALIASES:
        return _ALIASES[low]
    if "-" in low:
        head = low.split("-")[0]
        if head in _ALIASES:
            return _ALIASES[head]
    return DEFAULT


def set_language(code: str | None) -> str:
    global _current
    _current = normalize(code)
    return _current


def current_language() -> str:
    return _current


def language_label(code: str) -> str:
    c = normalize(code)
    for k, lab in LANGUAGES:
        if k == c:
            return lab
    return LANGUAGES[0][1]


def _to_traditional(text: str) -> str:
    hit = _ZH_TW.get(text)
    if hit:
        return hit
    if not _S2T:
        return text
    return "".join(_S2T.get(ch, ch) for ch in text)


_NSFW_DISCLAIMER_TEXTS = {'zh-CN': 'NSFW 词库使用告知与免责声明\n\n一、定义与适用范围\n1.1 本告知所称“NSFW 词库”，系指 KoeSub 软件中与成人向语言内容相关的术语、译名、标题索引、语音识别纠错及翻译风格参考数据（以下简称“本功能”）。\n1.2 本功能仅作为字幕识别与翻译的技术辅助工具，不构成对任何作品、内容或用途的推荐、认可、授权或传播。\n\n二、用户资格\n2.1 本功能仅面向具有完全民事行为能力且达到所在司法辖区法定成年年龄的用户（通常为年满 18 周岁；如当地法定成年年龄更高，以当地规定为准）。\n2.2 未达到法定年龄者不得启用或使用本功能。\n\n三、合法使用义务\n3.1 用户应自行了解并遵守其所在国家或地区的法律、行政法规、监管规定、司法解释及平台规则。\n3.2 用户不得利用本功能制作、复制、发布、传播、储存、交易、出租、修改或协助他人实施任何违法或侵权内容，包括但不限于涉及未成年人、非自愿行为、淫秽色情、暴力恐怖、诈骗、敲诈、骚扰、仇恨言论，或侵犯他人隐私权、知识产权、人格权等合法权益的内容。\n3.3 用户应自行确保其获取、处理、保存及使用相关素材的合法性，并自行承担内容审核与合规管理责任。\n\n四、内容来源与不作担保\n本功能的参考数据可能来源于公开语料、用户自行整理或第三方资源。开发者不对其完整性、准确性、时效性、合法性作出任何明示或默示保证，亦不保证本功能能够满足用户的任何特定用途或法律要求。\n\n五、免责声明与责任限制\n在适用法律允许的最大范围内，开发者、贡献者、维护者及相关权利人按“现状”提供本功能，不作任何明示或默示担保，包括但不限于适销性、特定用途适用性、不侵权及无错误运行。对于用户启用、使用或无法使用本功能所导致的任何直接、间接、附带、特殊、惩罚性损害或数据损失，开发者不承担任何责任。\n\n六、用户赔偿责任\n因用户使用本功能或违反本告知而引发的任何第三方索赔、投诉、举报、行政处罚、诉讼、仲裁或其他法律程序，由用户独立处理并承担全部责任及费用；由此给开发者造成损失的，用户应予以赔偿并使其免受损害。\n\n七、告知的接受与变更\n用户阅读本告知满 30 秒后点击“同意并开启”，即表示其已充分阅读、理解并不可撤销地同意本告知全部内容。如不同意，应点击“取消 / 不同意”并停止使用本功能。开发者有权随时更新本告知，更新版本自发布之日起生效。\n\n（本功能仅供合法的个人学习与技术研究使用。）', 'en': 'NSFW LEXICON NOTICE AND DISCLAIMER\n\n1. Definitions and Scope\n1.1 "NSFW Lexicon" means the terminology, translated titles, title index, ASR correction, and translation-style reference data relating to adult-oriented language content provided within KoeSub software ("the Feature").\n1.2 The Feature is a technical aid for subtitle recognition and translation only. It does not constitute a recommendation, endorsement, authorization, or dissemination of any work, content, or use.\n\n2. Eligibility\n2.1 The Feature is intended solely for adults who have full civil capacity under the laws of their jurisdiction (generally 18 years of age or older; if the local age of majority is higher, that age applies).\n2.2 Persons below the applicable legal age must not enable or use the Feature.\n\n3. Lawful Use\n3.1 Users are solely responsible for ascertaining and complying with all applicable laws, administrative regulations, regulatory requirements, judicial interpretations, and platform rules in their jurisdiction.\n3.2 Users must not use the Feature to create, reproduce, publish, disseminate, store, trade, rent, modify, or assist others in producing any unlawful or infringing content, including content involving minors, non-consensual acts, obscenity or pornography, violence or terrorism, fraud, extortion, harassment, hate speech, or infringement of privacy, intellectual property, personality rights, or other rights.\n3.3 Users are solely responsible for ensuring the legality of any material they obtain, process, store, or use, and for content review and compliance management.\n\n4. Content and No Warranty\nThe reference data may be derived from public corpora, user-compiled materials, or third-party resources. The Developer makes no representation or warranty as to its completeness, accuracy, timeliness, or legality, and does not warrant that the Feature will meet any particular purpose or legal requirement of the User.\n\n5. Disclaimer and Limitation of Liability\nTo the maximum extent permitted by applicable law, the Developer, contributors, maintainers, and rights holders provide the Feature "AS IS" without any express or implied warranty, including merchantability, fitness for a particular purpose, non-infringement, and error-free operation. In no event shall the Developer be liable for any direct, indirect, incidental, special, punitive, or consequential damages, or loss of data, arising from or relating to the User\'s enabling, use of, or inability to use the Feature.\n\n6. User Indemnity\nThe User shall solely defend, hold harmless, and indemnify the Developer from and against any third-party claims, complaints, reports, administrative penalties, litigation, arbitration, or other legal proceedings arising from the User\'s use of the Feature or breach of this Notice, including all costs and expenses. The User shall compensate the Developer for any loss caused thereby.\n\n7. Acceptance and Amendments\nBy clicking "Agree and Enable" after reading this Notice for 30 seconds, the User confirms that they have fully read, understood, and irrevocably accepted all terms hereof. If the User does not agree, they must click "Cancel / Decline" and cease using the Feature. The Developer may update this Notice at any time; the updated version takes effect upon publication.\n\n(The Feature is provided solely for lawful personal study and technical research.)', 'ja': 'NSFW レキシコン使用告知・免責事項\n\n1. 定義・適用範囲\n1.1 本告知における「NSFW レキシコン」とは、KoeSub ソフトウェア内で成人向け言語コンテンツに関連して提供される用語、訳名、タイトル索引、音声認識補正および翻訳スタイルの参考データ（以下「本機能」）をいいます。\n1.2 本機能は字幕認識・翻訳の技術補助にすぎず、いかなる作品・コンテンツ・用途の推奨、承認、許諾または頒布を意味するものではありません。\n\n2. 利用資格\n2.1 本機能は、所在法域の法令上完全な行為能力を有し法定成年年齢に達した利用者（通常 18 歳以上。現地の法定成年年齢がより高い場合はその年齢による）のみを対象とします。\n2.2 法定年齢に達しない者は本機能を有効化または使用できません。\n\n3. 適法利用の義務\n3.1 利用者は、所在国・地域の法令、行政規制、監督規則、司法解釈およびプラットフォーム規則を自ら確認し遵守するものとします。\n3.2 利用者は本機能を利用して、違法または権利侵害となる内容を制作、複製、公開、送信、保存、取引、貸与、改変し、または他者によるそれらの行為を助長してはなりません。これには未成年者、非同意、わいせつ・ポルノ、暴力・テロ、詐欺、恐喝、嫌がらせ、ヘイトスピーチ、プライバシー・知的財産・人格権等の侵害が含まれますがこれらに限りません。\n3.3 利用者は、取得・処理・保存・使用する素材の適法性を自ら確保し、内容審査およびコンプライアンス管理の責任を負うものとします。\n\n4. コンテンツおよび無保証\n参考データは公開コーパス、利用者作成資料または第三者資源に由来する場合があります。開発者はその完全性、正確性、最新性、適法性についていかなる明示・黙示の保証も行わず、特定目的・法的要件への適合性も保証しません。\n\n5. 免責・責任制限\n適用法令の許す最大限の範囲で、開発者、貢献者、保守者および権利者は本機能を「現状有姿」で提供し、商品性、特定目的適合性、非侵害性、エラー不在を含むいかなる明示・黙示の保証も行いません。本機能の有効化、利用または利用不能に起因する直接的・間接的・付随的・特別・懲罰的損害またはデータ損失について、開発者は一切責任を負いません。\n\n6. 利用者の補償\n本機能の利用または本告知違反により第三者からの請求、苦情、通報、行政処分、訴訟、仲裁その他の法的手続が生じた場合、利用者が単独で対応し全責任と費用を負担するものとします。これにより開発者に損害が生じた場合、利用者はこれを賠償し開発者を免責させるものとします。\n\n7. 同意および変更\n本告知を 30 秒間閲覧したうえで「同意して有効化」をクリックした時点で、利用者は本告知の全条項を十分に読み理解し撤回不能に同意したものとみなされます。同意しない場合は「キャンセル / 同意しない」をクリックし本機能の使用を中止してください。開発者は本告知を随時変更でき、変更版は公開日に効力を生じます。\n\n（本機能は適法な個人の学習および技術研究のみに提供されます。）', 'ko': 'NSFW 어휘집 사용 고지 및 면책 조항\n\n1. 정의 및 적용 범위\n1.1 "NSFW 어휘집"이란 KoeSub 소프트웨어에서 성인 지향 언어 콘텐츠와 관련하여 제공되는 용어, 번역 제목, 제목 색인, 음성 인식 교정 및 번역 스타일 참고 데이터(이하 "본 기능")를 말합니다.\n1.2 본 기능은 자막 인식 및 번역을 위한 기술 보조 수단일 뿐이며, 어떠한 작품·콘텐츠·용도에 대한 추천, 승인, 허가 또는 배포를 의미하지 않습니다.\n\n2. 이용 자격\n2.1 본 기능은 해당 관할 법령상 완전한 행위능력을 갖추고 법정 성년 연령에 도달한 사용자(통상 만 18세 이상, 현지 법정 성년 연령이 더 높은 경우 그에 따름)만 이용할 수 있습니다.\n2.2 법정 연령에 도달하지 않은 자는 본 기능을 활성화하거나 이용할 수 없습니다.\n\n3. 적법 사용 의무\n3.1 사용자는 거주 국가·지역의 법률, 행정 규정, 감독 규칙, 사법 해석 및 플랫폼 규칙을 스스로 확인하고 준수해야 합니다.\n3.2 사용자는 본 기능을 이용하여 위법하거나 권리를 침해하는 콘텐츠를 제작, 복제, 게시, 전송, 저장, 거래, 대여, 수정하거나 타인의 그러한 행위를 도와서는 안 됩니다. 여기에는 미성년자, 비동의 행위, 음란·포르노, 폭력·테러, 사기, 갈취, 괴롭힘, 혐오 발언, 프라이버시·지식재산권·인격권 침해 등이 포함되나 이에 한정되지 않습니다.\n3.3 사용자는 취득·처리·저장·이용하는 자료의 적법성을 스스로 확보하고 콘텐츠 검토 및 준법 관리 책임을 부담합니다.\n\n4. 콘텐츠 및 무보증\n참고 데이터는 공개 코퍼스, 사용자 정리 자료 또는 제3자 자료에서 유래할 수 있습니다. 개발자는 그 완전성, 정확성, 최신성, 적법성에 대해 어떠한 명시적 또는 묵시적 보증도 하지 않으며, 특정 목적이나 법적 요건에의 적합성을 보증하지 않습니다.\n\n5. 면책 및 책임 제한\n적용 법령이 허용하는 최대 범위에서 개발자, 기여자, 유지관리자 및 권리자는 본 기능을 "있는 그대로" 제공하며 상품성, 특정 목적 적합성, 비침해성, 오류 부재를 포함한 어떠한 명시적·묵시적 보증도 하지 않습니다. 본 기능의 활성화, 이용 또는 이용 불가로 인한 직접·간접·부수적·특별·징벌적 손해 또는 데이터 손실에 대해 개발자는 책임을 지지 않습니다.\n\n6. 사용자 보상\n본 기능의 이용 또는 본 고지 위반으로 제3자 청구, 민원, 신고, 행정 처분, 소송, 중재 또는 기타 법적 절차가 발생하는 경우 사용자가 단독으로 대응하고 모든 책임과 비용을 부담합니다. 이로 인해 개발자에게 손해가 발생한 경우 사용자는 이를 배상하고 개발자를 면책시켜야 합니다.\n\n7. 동의 및 변경\n본 고지를 30초 동안 읽은 후 "동의하고 활성화"를 클릭하면 사용자는 본 고지의 모든 조항을 충분히 읽고 이해하였으며 취소 불가하게 동의한 것으로 간주됩니다. 동의하지 않는 경우 "취소 / 동의 안 함"을 클릭하고 본 기능 사용을 중단해야 합니다. 개발자는 본 고지를 언제든지 변경할 수 있으며 변경본은 게시일부터 효력을 발생합니다.\n\n(본 기능은 적법한 개인 학습 및 기술 연구 목적으로만 제공됩니다.)', 'es': 'AVISO LEGAL Y DESCARGO DE RESPONSABILIDAD DEL LÉXICO NSFW\n\n1. Definiciones y ámbito\n1.1 "Léxico NSFW" se refiere a los datos de referencia sobre terminología, títulos traducidos, índice de títulos, corrección ASR y estilo de traducción relacionados con contenido lingüístico para adultos suministrados en el software KoeSub ("la Función").\n1.2 La Función es solo un auxiliar técnico para el reconocimiento y la traducción de subtítulos; no constituye recomendación, respaldo, autorización ni difusión de ninguna obra, contenido o uso.\n\n2. Elegibilidad\n2.1 La Función se dirige exclusivamente a adultos con plena capacidad civil conforme a las leyes de su jurisdicción (normalmente 18 años o más; si la mayoría de edad local es superior, se aplicará esta).\n2.2 Las personas menores de la edad legal aplicable no deben activar ni utilizar la Función.\n\n3. Uso lícito\n3.1 El usuario es el único responsable de conocer y cumplir las leyes, reglamentos administrativos, requisitos regulatorios, interpretaciones judiciales y normas de plataforma aplicables en su jurisdicción.\n3.2 El usuario no podrá utilizar la Función para crear, reproducir, publicar, difundir, almacenar, comercializar, alquilar, modificar o ayudar a otros a producir contenido ilegal o infractor, incluido el relacionado con menores, actos no consentidos, obscenidad o pornografía, violencia o terrorismo, fraude, extorsión, acoso, discurso de odio o vulneración de la privacidad, propiedad intelectual, derechos de la personalidad u otros derechos.\n3.3 El usuario es el único responsable de garantizar la legalidad del material que obtenga, procese, almacene o utilice, así como de su revisión y cumplimiento normativo.\n\n4. Contenido y ausencia de garantías\nLos datos de referencia pueden provenir de corpus públicos, materiales elaborados por el usuario o recursos de terceros. El Desarrollador no ofrece manifestación ni garantía alguna sobre su integridad, exactitud, actualidad o legalidad, ni garantiza que la Función satisfaga fines particulares o requisitos legales del usuario.\n\n5. Descargo y limitación de responsabilidad\nEn la máxima medida permitida por la ley aplicable, el Desarrollador, colaboradores, mantenedores y titulares de derechos suministran la Función "TAL CUAL", sin garantía expresa o implícita alguna, incluidas comerciabilidad, idoneidad para un fin determinado, no infracción y funcionamiento sin errores. En ningún caso el Desarrollador responderá por daños directos, indirectos, incidentales, especiales, punitivos o consecuentes, ni por pérdida de datos, derivados de la activación, uso o imposibilidad de uso de la Función.\n\n6. Indemnización del usuario\nEl usuario asumirá en exclusiva la defensa, mantendrá indemne y resarcirá al Desarrollador frente a reclamaciones de terceros, quejas, denuncias, sanciones administrativas, litigios, arbitrajes u otros procedimientos legales derivados del uso de la Función o del incumplimiento de este Aviso, incluidos todos los costes y gastos. El usuario compensará al Desarrollador por cualquier pérdida causada.\n\n7. Aceptación y modificaciones\nAl pulsar "Aceptar y activar" tras leer este Aviso durante 30 segundos, el usuario confirma haber leído, comprendido y aceptado irrevocablemente todos sus términos. Si no está de acuerdo, deberá pulsar "Cancelar / No acepto" y cesar el uso de la Función. El Desarrollador podrá actualizar este Aviso en cualquier momento; la versión actualizada surtirá efecto desde su publicación.\n\n(La Función se ofrece únicamente para estudio personal lícito e investigación técnica.)', 'ru': 'УВЕДОМЛЕНИЕ И ОТКАЗ ОТ ОТВЕТСТВЕННОСТИ ЗА NSFW-ЛЕКСИКОН\n\n1. Определения и сфера действия\n1.1 «NSFW-лексикон» означает справочные данные о терминологии, переводе названий, указателе названий, исправлении ASR и стиле перевода, относящиеся к контенту для взрослых в программном обеспечении KoeSub («Функция»).\n1.2 Функция является исключительно техническим вспомогательным средством для распознавания и перевода субтитров и не является рекомендацией, одобрением, разрешением или распространением каких-либо произведений, контента или способов использования.\n\n2. Условия допуска\n2.1 Функция предназначена только для совершеннолетних лиц, обладающих полной дееспособностью по законодательству своей юрисдикции (как правило, 18 лет и старше; если местный возраст совершеннолетия выше, применяется он).\n2.2 Лица, не достигшие применимого законного возраста, не вправе включать или использовать Функцию.\n\n3. Обязанность законного использования\n3.1 Пользователь самостоятельно обязан ознакомиться и соблюдать применимые законы, нормативные акты, требования регуляторов, судебные толкования и правила платформ своей юрисдикции.\n3.2 Пользователь не вправе использовать Функцию для создания, воспроизведения, публикации, распространения, хранения, торговли, сдачи в аренду, изменения или содействия другим в создании незаконного или нарушающего права контента, в том числе связанного с несовершеннолетними, принуждением, непристойностью или порнографией, насилием или терроризмом, мошенничеством, вымогательством, домогательствами, разжиганием ненависти либо нарушением неприкосновенности частной жизни, интеллектуальной собственности, личных неимущественных прав и иных прав.\n3.3 Пользователь самостоятельно обеспечивает законность получаемых, обрабатываемых, хранимых и используемых материалов и несёт ответственность за проверку контента и соблюдение требований.\n\n4. Контент и отсутствие гарантий\nСправочные данные могут происходить из открытых корпусов, материалов пользователя или сторонних ресурсов. Разработчик не даёт никаких явных или подразумеваемых заверений и гарантий в отношении их полноты, точности, актуальности или законности и не гарантирует соответствие Функции каким-либо конкретным целям или правовым требованиям Пользователя.\n\n5. Отказ от ответственности и её ограничение\nВ максимально допустимой применимым правом степени Разработчик, участники, сопровождающие и правообладатели предоставляют Функцию «КАК ЕСТЬ» без каких-либо явных или подразумеваемых гарантий, включая товарную пригодность, пригодность для конкретной цели, отсутствие нарушений прав и безошибочную работу. Разработчик ни при каких обстоятельствах не несёт ответственности за прямые, косвенные, случайные, особые, штрафные или последующие убытки, а также утрату данных, возникшие вследствие включения, использования или невозможности использования Функции.\n\n6. Возмещение пользователем\nПользователь самостоятельно урегулирует и несёт все расходы по любым претензиям третьих лиц, жалобам, сообщениям, административным санкциям, судебным разбирательствам, арбитражу или иным правовым процедурам, возникшим из-за использования Функции или нарушения настоящего Уведомления, и возместит Разработчику причинённые убытки, освободив его от ответственности.\n\n7. Принятие и изменения\nНажав «Принять и включить» после ознакомления с Уведомлением в течение 30 секунд, Пользователь подтверждает, что полностью прочитал, понял и безотзывно принял все его условия. При несогласии необходимо нажать «Отмена / не согласен» и прекратить использование Функции. Разработчик вправе изменять Уведомление в любое время; новая редакция вступает в силу с момента публикации.\n\n(Функция предоставляется исключительно для законного личного обучения и технических исследований.)', 'fr': "AVIS ET CLAUSE DE NON-RESPONSABILITÉ DU LEXIQUE NSFW\n\n1. Définitions et champ d'application\n1.1 Le « Lexique NSFW » désigne les données de référence relatives à la terminologie, aux titres traduits, à l'index des titres, à la correction ASR et au style de traduction concernant du contenu linguistique pour adultes fournies dans le logiciel KoeSub (« la Fonction »).\n1.2 La Fonction n'est qu'une aide technique à la reconnaissance et à la traduction de sous-titres ; elle ne constitue ni recommandation, ni validation, ni autorisation, ni diffusion d'une œuvre, d'un contenu ou d'un usage.\n\n2. Éligibilité\n2.1 La Fonction s'adresse exclusivement aux personnes majeures jouissant de la pleine capacité civile selon les lois de leur juridiction (généralement 18 ans ou plus ; si la majorité légale locale est supérieure, celle-ci s'applique).\n2.2 Les personnes n'ayant pas atteint l'âge légal applicable ne doivent ni activer ni utiliser la Fonction.\n\n3. Usage licite\n3.1 L'utilisateur est seul responsable de connaître et de respecter les lois, règlements administratifs, exigences réglementaires, interprétations judiciaires et règles de plateforme applicables dans sa juridiction.\n3.2 L'utilisateur ne doit pas utiliser la Fonction pour créer, reproduire, publier, diffuser, stocker, commercialiser, louer, modifier ou aider autrui à produire un contenu illicite ou contrefaisant, notamment relatif aux mineurs, aux actes non consentis, à l'obscénité ou à la pornographie, à la violence ou au terrorisme, à la fraude, à l'extorsion, au harcèlement, aux discours haineux ou à la violation de la vie privée, de la propriété intellectuelle, des droits de la personnalité ou d'autres droits.\n3.3 L'utilisateur est seul responsable de la légalité des éléments qu'il obtient, traite, conserve ou utilise, ainsi que du contrôle des contenus et de la conformité.\n\n4. Contenu et absence de garantie\nLes données de référence peuvent provenir de corpus publics, de documents élaborés par l'utilisateur ou de ressources tierces. Le Développeur ne donne aucune déclaration ni garantie quant à leur exhaustivité, exactitude, actualité ou légalité, et ne garantit pas que la Fonction réponde à un objectif particulier ou à une exigence légale de l'utilisateur.\n\n5. Exclusion et limitation de responsabilité\nDans la mesure maximale permise par la loi applicable, le Développeur, les contributeurs, mainteneurs et titulaires de droits fournissent la Fonction « EN L'ÉTAT », sans garantie expresse ou implicite, y compris de qualité marchande, d'adéquation à un usage particulier, d'absence de contrefaçon et de fonctionnement sans erreur. Le Développeur ne saurait en aucun cas être tenu responsable des dommages directs, indirects, accessoires, spéciaux, punitifs ou consécutifs, ni des pertes de données résultant de l'activation, de l'utilisation ou de l'impossibilité d'utiliser la Fonction.\n\n6. Indemnisation par l'utilisateur\nL'utilisateur assume seul la défense et indemnise le Développeur contre toute réclamation de tiers, plainte, signalement, sanction administrative, action en justice, arbitrage ou autre procédure légale découlant de l'utilisation de la Fonction ou de la violation du présent Avis, y compris tous frais et dépenses. Il compense le Développeur de toute perte en résultant.\n\n7. Acceptation et modifications\nEn cliquant sur « Accepter et activer » après avoir lu le présent Avis pendant 30 secondes, l'utilisateur confirme avoir pleinement lu, compris et accepté irrévocablement l'ensemble de ses termes. En cas de refus, il doit cliquer sur « Annuler / Refuser » et cesser d'utiliser la Fonction. Le Développeur peut modifier cet Avis à tout moment ; la version mise à jour prend effet dès sa publication.\n\n(La Fonction est fournie uniquement à des fins d'étude personnelle licite et de recherche technique.)", 'de': 'HINWEIS UND HAFTUNGSAUSSCHLUSS FÜR DAS NSFW-LEXIKON\n\n1. Begriffe und Geltungsbereich\n1.1 „NSFW-Lexikon“ bezeichnet Referenzdaten zu Terminologie, übersetzten Titeln, Titelindex, ASR-Korrektur und Übersetzungsstil im Zusammenhang mit für Erwachsene bestimmten Sprachinhalten in der KoeSub-Software („die Funktion“).\n1.2 Die Funktion ist ausschließlich ein technisches Hilfsmittel für Untertitelerkennung und -übersetzung und stellt keine Empfehlung, Billigung, Genehmigung oder Verbreitung von Werken, Inhalten oder Nutzungen dar.\n\n2. Teilnahmeberechtigung\n2.1 Die Funktion richtet sich ausschließlich an volljährige Personen mit voller Geschäftsfähigkeit nach dem Recht ihrer Rechtsordnung (in der Regel ab 18 Jahren; ist die örtliche Volljährigkeitsgrenze höher, gilt diese).\n2.2 Personen unter dem anwendbaren gesetzlichen Mindestalter dürfen die Funktion weder aktivieren noch nutzen.\n\n3. Rechtmäßige Nutzung\n3.1 Nutzer sind allein dafür verantwortlich, die in ihrer Rechtsordnung geltenden Gesetze, Verwaltungsvorschriften, behördlichen Anforderungen, gerichtlichen Auslegungen und Plattformregeln zu kennen und einzuhalten.\n3.2 Nutzer dürfen die Funktion nicht nutzen, um rechtswidrige oder rechtsverletzende Inhalte herzustellen, zu vervielfältigen, zu veröffentlichen, zu verbreiten, zu speichern, zu handeln, zu vermieten, zu verändern oder Dritten dabei zu helfen; dies umfasst insbesondere Inhalte mit Minderjährigen, nicht einvernehmlichen Handlungen, Obszönität oder Pornografie, Gewalt oder Terrorismus, Betrug, Erpressung, Belästigung, Hassrede oder Verletzungen von Privatsphäre, geistigem Eigentum, Persönlichkeitsrechten oder sonstigen Rechten.\n3.3 Nutzer sind allein dafür verantwortlich, die Rechtmäßigkeit der von ihnen beschafften, verarbeiteten, gespeicherten oder verwendeten Materialien sicherzustellen, sowie für Inhaltsprüfung und Compliance.\n\n4. Inhalte und Gewährleistungsausschluss\nDie Referenzdaten können aus öffentlichen Korpora, vom Nutzer zusammengestellten Materialien oder Ressourcen Dritter stammen. Der Entwickler übernimmt keinerlei Zusicherung oder Gewährleistung hinsichtlich Vollständigkeit, Richtigkeit, Aktualität oder Rechtmäßigkeit und gewährleistet nicht, dass die Funktion bestimmte Zwecke oder rechtliche Anforderungen des Nutzers erfüllt.\n\n5. Haftungsausschluss und Haftungsbeschränkung\nSoweit gesetzlich zulässig, stellen der Entwickler, Mitwirkende, Betreuer und Rechteinhaber die Funktion „WIE BESEHEN“ ohne ausdrückliche oder stillschweigende Gewährleistung bereit, einschließlich Marktgängigkeit, Eignung für einen bestimmten Zweck, Nichtverletzung und Fehlerfreiheit. Der Entwickler haftet unter keinen Umständen für direkte, indirekte, neben-, besondere, punitive oder Folgeschäden oder Datenverluste, die aus der Aktivierung, Nutzung oder Nichtnutzbarkeit der Funktion entstehen.\n\n6. Freistellung durch den Nutzer\nDer Nutzer verteidigt und stellt den Entwickler von allen Ansprüchen Dritter, Beschwerden, Meldungen, behördlichen Sanktionen, Gerichts- oder Schiedsverfahren oder sonstigen rechtlichen Verfahren frei, die aus der Nutzung der Funktion oder einem Verstoß gegen diesen Hinweis entstehen, einschließlich aller Kosten und Auslagen. Er ersetzt dem Entwickler alle dadurch entstandenen Schäden.\n\n7. Zustimmung und Änderungen\nMit dem Klick auf „Zustimmen und aktivieren“ nach 30 Sekunden Lektüre dieses Hinweises bestätigt der Nutzer, alle Bedingungen vollständig gelesen, verstanden und unwiderruflich angenommen zu haben. Bei Ablehnung muss er auf „Abbrechen / Ablehnen“ klicken und die Nutzung der Funktion einstellen. Der Entwickler kann diesen Hinweis jederzeit ändern; die geänderte Fassung wird mit Veröffentlichung wirksam.\n\n(Die Funktion wird ausschließlich für rechtmäßiges persönliches Studium und technische Forschung bereitgestellt.)'}


def nsfw_disclaimer_text():
    """返回当前界面语言版本的 NSFW 词库免责声明全文（zh-TW 自动转换为繁体）。"""
    if _current == "zh-TW":
        return _to_traditional(_NSFW_DISCLAIMER_TEXTS["zh-CN"])
    return _NSFW_DISCLAIMER_TEXTS.get(_current) or _NSFW_DISCLAIMER_TEXTS["zh-CN"]



TR['en'].update({
    '番名总表（统一库）': 'Title Master (Unified)',
    '番名总表（中文 ｜ 日文 ｜ 英文/罗马名）': 'Title Master (CN | JP | EN/Romaji)',
    '由个人 TXT 番名总表统一去重生成；搜索、文件名与文件夹自动匹配、术语表定位共用这一份索引。': 'Built from the personal TXT title master with unified deduplication; search, filename/folder auto-matching, and glossary lookup all use this single index.',
    '角色 / 系列术语库': 'Character / Series Glossary',
})

TR['en'].update({'正片：语音识别 + 精翻': 'Main feature: ASR + refined translation', '日文精翻流程（TW / C2 / MOSS）': 'Japanese refined pipeline (TW / C2 / MOSS)', '硬字幕 / 画面 OCR：只识别不翻译': 'Hard subtitles / screen OCR: recognize only', '硬字幕、画面文字；识别语言和格式可选': 'Hard subtitles and on-screen text; language and format selectable', 'Galgame：OCR + ASR 融合': 'Galgame: OCR + ASR fusion', '游戏对话 OCR 与语音识别融合，单次处理一个视频': 'Fuses game dialogue OCR with ASR; processes one video at a time', '多语言：识别 + 翻译': 'Multilingual: recognize + translate', '源语言/目标语言/排布可选；韩语、英语、日语等': 'Choose source language, target language and layout; Korean, English, Japanese and more', '正片：语音识别 + 精翻 ': 'Main feature: ASR + refined translation', 'C2 高速（Cohere 2.0 + 翻译）': 'C2 Fast (Cohere 2.0 + translation)', 'Cohere C2 2.0（14 语种 · 极速）': 'Cohere C2 2.0 (14 languages · fastest)', 'Cohere C2 2.0 Nano（14 语种 · 最快）': 'Cohere C2 2.0 Nano (14 languages · fastest)', 'MOSS 0.9B（中/日/韩/英）': 'MOSS 0.9B (ZH/JA/KO/EN)', 'MOSS 精修（质量优先，含共识）': 'MOSS Refined (quality first, with consensus)', 'MOSS 快速（跳过共识 + 翻译）': 'MOSS Fast (skip consensus + translation)', 'TW 旧流程（TransWithAI）': 'TW Legacy (TransWithAI)', 'Whisper large-v3-turbo（多语言推荐 · 快）': 'Whisper large-v3-turbo (recommended multilingual · fast)', 'Whisper large-v3（质量优先）': 'Whisper large-v3 (quality first)', 'MOSS 精修': 'MOSS Refined', 'C2 高速': 'C2 Fast', '简日双语': 'Simplified Chinese + Japanese (bilingual)', '简体中文': 'Simplified Chinese', '繁体中文': 'Traditional Chinese', '日文原文': 'Japanese original', '全部语言（分类归档）': 'All languages (categorized)', '双语（原文 + 中文）': 'Bilingual (Original + Chinese)', '只要原文（日/韩/其他语言）': 'Original only (JP / KO / Other)', '都要（双语 / 简体 / 繁体 / 原文）': 'All (Bilingual / Simplified / Traditional / Original)', 'GalTransl-v4-4B（更快 · Vulkan）': 'GalTransl-v4-4B (faster · Vulkan)', 'GalTransl-7B-v2.6（经典 · Vulkan）': 'GalTransl-7B-v2.6 (classic · Vulkan)', 'Hy-MT3-7B（备选 · Vulkan）': 'Hy-MT3-7B (alternative · Vulkan)', 'Hy-MT3-30B（最慢 · 质量优先）': 'Hy-MT3-30B (slowest · quality first)', 'Qwen3-VL-8B（通用多语）': 'Qwen3-VL-8B (general multilingual)', '对话 / 字幕轨道': 'Dialogue / subtitle track', '整页识别（漫画 / 说明页）': 'Full page (manga / text page)', '中文 / 日文 / 英文 / 多语种（PP-OCRv6）': 'Chinese / Japanese / English / multilingual (PP-OCRv6)', '韩语（PP-OCRv5 韩语专用）': 'Korean (PP-OCRv5 Korean)', '俄语（PP-OCRv5 俄语专用）': 'Russian (PP-OCRv5 Russian)', '泰语（PP-OCRv5 泰语专用）': 'Thai (PP-OCRv5 Thai)', '识别引擎': 'Recognition engine', '输出语言': 'Output language', '输出格式': 'Output format', '翻译模型': 'Translation model', '文件名加时间戳后缀（防覆盖）': 'Add timestamp suffix to filename (prevent overwrite)', '字幕位置': 'Subtitle area', 'OCR 格式': 'OCR format', 'OCR 语言': 'OCR language', '源语言': 'Source language', '翻译到': 'Translate to', '字幕排布': 'Subtitle layout', '只要原文': 'Original only', '只要译文': 'Translation only', '双语：原文在上，译文在下': 'Bilingual: original on top, translation below', '双语：译文在上，原文在下': 'Bilingual: translation on top, original below', '语音引擎': 'Speech engine', '就绪': 'Ready', '未选中': 'No selection', '多语言：先选识别引擎，再选源语言/翻译到/排布；只显示该模型真正支持的语言和翻译模型。只要原文时会跳过翻译。': 'Multilingual: choose the engine first, then source language, target language and layout. Only supported languages and translation models are listed. Original only skips translation.', 'OCR 只识别硬字幕与画面文字；按已安装的 OCR 语言包选择，输出同名 ASS / SRT。': 'OCR recognizes hard subtitles and on-screen text only; choose an installed OCR language pack. Outputs same-name ASS / SRT.', 'OCR 与语音识别互补，处理单个视频。': 'OCR and speech recognition complement each other; processes a single video.', 'C2 最快，MOSS 最准，MOSS 快速兼顾速度与质量。': 'C2 is fastest, MOSS is most accurate, and MOSS Fast balances speed and quality.', '音频就绪：可播放 / 静音 / 拖动时间轴预览': 'Audio ready: play / mute / drag timeline to preview', '尚未加载字幕': 'No subtitle loaded', '已加载视频预览；未找到同名字幕': 'Video preview loaded; no same-name subtitle found', '正在加载视频画面…': 'Loading video frame…', '正在加载视频预览画面…': 'Loading video preview…', '选择要预览的视频': 'Choose a video to preview', '视频文件': 'Video files', '所有文件': 'All files', '已静音（视频画面与时间轴继续播放）': 'Muted (video and timeline keep playing)', '已取消静音': 'Unmuted', '请先加载视频': 'Load a video first', '正在加载视频…': 'Loading video…', '放大视频': 'Enlarge video', '还原视频': 'Restore video', '放大视频到铺满屏幕': 'Enlarge video to fill screen', '快捷键': 'Shortcuts', '快捷键一览': 'Shortcut list', '音频频谱': 'Audio spectrum', 'Ctrl+滚轮缩放 · 双击复位': 'Ctrl+wheel to zoom · double-click to reset', '00:00:01.234 或秒数': '00:00:01.234 or seconds', '设开始': 'Set start', '设结束': 'Set end', '在光标处拆分': 'Split at cursor', '合并下一句': 'Merge with next', '调轴…': 'Shift timing…', '共 0 条': '0 lines', '开始时间': 'Start time', '结束时间': 'End time', '字/秒': 'CPS', '样式': 'Style', '定位到此句': 'Jump to this line', '设开始 = 当前播放时间': 'Set start = current playback time', '设结束 = 当前播放时间': 'Set end = current playback time', '在光标处拆分为两句': 'Split into two lines at cursor', '与下一句合并': 'Merge with next line', '在此句后新增': 'Add after this line', '上移': 'Move up', '下移': 'Move down', '平移时间（调轴，所选行）…': 'Shift timing (selected lines)…', '按开始时间排序': 'Sort by start time', '删除此句': 'Delete this line', '导出内容': 'Export content', '自动保存到视频目录': 'Auto-save to video folder', '字幕输出': 'Subtitle output', '字幕文本为空，未自动应用（可点「删除」移除该句）': 'Subtitle text is empty; not applied (click Delete to remove this line)', '结束时间必须大于开始时间，未自动应用': 'End time must be later than start time; not applied', '表格': 'Table', '文本': 'Text', '备注': 'Note', '原文（日 / 韩 / 其他语言）': 'Original (JP / KO / Other)', 'Default · 中文主字幕': 'Default · Chinese main subtitle', '原文+Default': 'Original+Default', '原文': 'Original', '双语': 'Bilingual', '繁': 'Trad.', '简': 'Simp.', '已保存（覆盖原文件）：{name}': 'Saved (overwrote file): {name}', '自动检测': 'Auto detect', '中文': 'Chinese', '日语': 'Japanese', '韩语': 'Korean', '英语': 'English', '法语': 'French', '德语': 'German', '西班牙语': 'Spanish', '葡萄牙语': 'Portuguese', '意大利语': 'Italian', '俄语': 'Russian', '阿拉伯语': 'Arabic', '越南语': 'Vietnamese', '泰语': 'Thai', '印度尼西亚语': 'Indonesian', '土耳其语': 'Turkish', '荷兰语': 'Dutch', '波兰语': 'Polish', '乌克兰语': 'Ukrainian', '印地语': 'Hindi', '粤语': 'Cantonese', '南非荷兰语': 'Afrikaans', '阿姆哈拉语': 'Amharic', '阿萨姆语': 'Assamese', '阿塞拜疆语': 'Azerbaijani', '巴什基尔语': 'Bashkir', '白俄罗斯语': 'Belarusian', '保加利亚语': 'Bulgarian', '孟加拉语': 'Bengali', '藏语': 'Tibetan', '布列塔尼语': 'Breton', '波斯尼亚语': 'Bosnian', '加泰罗尼亚语': 'Catalan', '捷克语': 'Czech', '威尔士语': 'Welsh', '丹麦语': 'Danish', '希腊语': 'Greek', '爱沙尼亚语': 'Estonian', '巴斯克语': 'Basque', '波斯语': 'Persian', '芬兰语': 'Finnish', '法罗语': 'Faroese', '加利西亚语': 'Galician', '古吉拉特语': 'Gujarati', '豪萨语': 'Hausa', '夏威夷语': 'Hawaiian', '希伯来语': 'Hebrew', '克罗地亚语': 'Croatian', '海地克里奥尔语': 'Haitian Creole', '匈牙利语': 'Hungarian', '亚美尼亚语': 'Armenian', '冰岛语': 'Icelandic', '爪哇语': 'Javanese', '格鲁吉亚语': 'Georgian', '哈萨克语': 'Kazakh', '高棉语': 'Khmer', '卡纳达语': 'Kannada', '拉丁语': 'Latin', '卢森堡语': 'Luxembourgish', '林加拉语': 'Lingala', '老挝语': 'Lao', '立陶宛语': 'Lithuanian', '拉脱维亚语': 'Latvian', '马尔加什语': 'Malagasy', '毛利语': 'Maori', '马其顿语': 'Macedonian', '马拉雅拉姆语': 'Malayalam', '蒙古语': 'Mongolian', '马拉地语': 'Marathi', '马来语': 'Malay', '马耳他语': 'Maltese', '缅甸语': 'Myanmar', '尼泊尔语': 'Nepali', '新挪威语': 'Norwegian Nynorsk', '挪威语': 'Norwegian', '奥克语': 'Occitan', '旁遮普语': 'Punjabi', '普什图语': 'Pashto', '罗马尼亚语': 'Romanian', '梵语': 'Sanskrit', '信德语': 'Sindhi', '僧伽罗语': 'Sinhala', '斯洛伐克语': 'Slovak', '斯洛文尼亚语': 'Slovenian', '绍纳语': 'Shona', '索马里语': 'Somali', '阿尔巴尼亚语': 'Albanian', '塞尔维亚语': 'Serbian', '巽他语': 'Sundanese', '瑞典语': 'Swedish', '斯瓦希里语': 'Swahili', '泰米尔语': 'Tamil', '泰卢固语': 'Telugu', '塔吉克语': 'Tajik', '土库曼语': 'Turkmen', '他加禄语': 'Tagalog', '鞑靼语': 'Tatar', '乌尔都语': 'Urdu', '乌兹别克语': 'Uzbek', '意第绪语': 'Yiddish', '约鲁巴语': 'Yoruba'})

TR['en'].update({'字幕工具': 'Subtitle tools', '当前': 'Current', '添加字幕': 'Add subtitle', '保存': 'Save', '已保存': 'Saved', '已加载视频与字幕：{chosen.name}': 'Loaded video and subtitle: {chosen.name}', '已加载视频：{vp.name}（未找到同名字幕，可点「打开字幕文件…」）': 'Loaded video: {vp.name} (no same-name subtitle; click “Open Subtitle File…”)', '语言': 'Language', '开始生成字幕': 'Start Generating', '打开输出目录': 'Open Output Folder', '播放视频': 'Play Video', '安装右键菜单': 'Install Context Menu'})

TR['en'].update({'修改后自动保存字幕': 'Auto-save subtitle after edits'})

def tr(text):
    """把界面文本翻译为当前语言；没有对应译文时返回原文。"""
    if not isinstance(text, str) or not text:
        return text
    if _current == DEFAULT:
        return text
    if _current == "zh-TW":
        return _to_traditional(text)
    table = TR.get(_current)
    if table:
        hit = table.get(text)
        if hit:
            return hit
    # 未收录到小语种时回退英文，避免界面在非中文模式下残留中文
    en = TR.get("en")
    if en:
        hit = en.get(text)
        if hit:
            return hit
    return text
TR['en'].update({
    "韩语转写快 · 实测 CER 0；缺点：安静段/伴奏处可能幻听、重复或无中生有": "Fast Korean transcription · CER 0 in test; con: may hallucinate, repeat, or invent text in silence/music",
    "多语言推荐 · 快；缺点：安静段/伴奏处可能幻听、重复或无中生有": "Recommended multilingual · fast; con: may hallucinate, repeat, or invent text in silence/music",
    "韩语质量优先 · 较慢；缺点：安静段/伴奏处也可能幻听或重复": "Korean quality first · slower; con: may still hallucinate or repeat in silence/music",
    "质量优先 · 较慢；缺点：安静段/伴奏处也可能幻听或重复": "Quality first · slower; con: may still hallucinate or repeat in silence/music",
    "韩语备选 · 14 语种极速；缺点：歌词和长段稳定性仍需人工校对": "Korean alternative · fast across 14 languages; con: lyrics and long passages still need manual review",
    "14 语种 · 极速；缺点：歌词和长段稳定性仍需人工校对": "14 languages · very fast; con: lyrics and long passages still need manual review",
    "韩语备选 · 14 语种最快；缺点：精度略低于 C2 标准版": "Korean alternative · fastest across 14 languages; con: slightly less accurate than C2 standard",
    "14 语种 · 最快；缺点：精度略低于 C2 标准版": "14 languages · fastest; con: slightly less accurate than C2 standard",
    "韩语备选 · 较稳；缺点：只支持中/日/韩/英四种语言": "Korean alternative · steadier; con: only Chinese/Japanese/Korean/English",
    "中/日/韩/英 · 较稳；缺点：只支持这四种语言": "Chinese/Japanese/Korean/English · steadier; con: only these four languages",
    "多语言：先选识别引擎（括号内已标注优缺点，Whisper 快但安静段/伴奏处可能幻听或重复），再选源语言/翻译到/排布；只要原文时会跳过翻译。": "Multilingual: pick an ASR engine first (pros/cons are noted in parentheses: Whisper is fast but may hallucinate or repeat in silence/music), then source language / target / layout; translation is skipped for source-only output.",
})

# 补充主界面 / 下载页 / 模式卡片 / OCR 输出选项等常用文案；其他语种缺少译文时会自动回退到这里
TR['en'].update({
    'C2 Cohere Transcribe 2.0 语音模型（约 4GB）': 'C2 Cohere Transcribe 2.0 speech model (approx. 4 GB)',
    'FlowOCR 屏幕字 OCR 运行环境（约 1.9GB，需 Python 3.12 / 3.13）': 'FlowOCR on-screen text OCR runtime (approx. 1.9 GB; requires Python 3.12 / 3.13)',
    'Galgame：OCR + ASR 融合 / 对照': 'Galgame: OCR + ASR fusion / comparison',
    'KoeSub - Python 环境损坏': 'KoeSub - Python environment damaged',
    'MOSS 0.9B 语音模型（约 1.8GB）': 'MOSS 0.9B speech model (approx. 1.8 GB)',
    'OCR 画面文字 + ASR 语音识别：可融合一条，也可原文+译文双轨对照': 'OCR on-screen text + ASR speech recognition: fuse into one track or compare original + translation on two tracks',
    'PP-OCRv6 硬字幕 OCR（约 30MB，需 FlowOCR 环境）': 'PP-OCRv6 hard-subtitle OCR (approx. 30 MB; requires FlowOCR runtime)',
    'Sakura-Galtransl-7B-v3.7 翻译模型（约 6.3GB）': 'Sakura-Galtransl-7B-v3.7 translation model (approx. 6.3 GB)',
    'Whisper large-v3-turbo 语音模型（约 1.6GB，韩语转中文推荐）': 'Whisper large-v3-turbo speech model (approx. 1.6 GB; recommended for Korean → Chinese)',
    '下载中…': 'Downloading…',
    '不显示 TXT / JSON 文件（不再生成 先看我_词库修改.txt / meta.json）': 'Hide TXT / JSON files (also stop generating 先看我_词库修改.txt / meta.json)',
    '不显示 TXT / JSON（不再生成）': 'Hide TXT / JSON (no longer generated)',
    '不透明背景': 'Opaque background',
    '中文单独（只要中文翻译）': 'Chinese only (translation only)',
    '中日双语（日文底部 + 中文底部）': 'Chinese + Japanese bilingual (Japanese on bottom + Chinese on bottom)',
    '中日双语（顶部日文 + 底部中文）': 'Chinese + Japanese bilingual (Japanese on top + Chinese on bottom, region-based)',
    'PP-OCRv6（默认，稳定快速）': 'PP-OCRv6 (default, fast and stable)',
    'GLM-OCR Q8（识别/空格更强，较慢）': 'GLM-OCR Q8 (better accuracy/spaces, slower)',
    'OCR 模型': 'OCR model',
    '默认 PP-OCRv6；想测试更高识别率可选 GLM-OCR Q8（仅支持对话/字幕轨道，不支持整页模式）': 'Default PP-OCRv6; choose GLM-OCR Q8 for higher accuracy/spaces (dialogue/subtitle track only, not full-page mode)',
    '仅显示当前番剧': 'Show current anime only',
    '从历史加载': 'Load from history',
    '偏移量格式不对': 'Invalid offset format',
    '先 OCR 识别原文，再本地翻译；单模型直出，或四款模型并排对照': 'Recognize the original with OCR first, then translate locally; use one model or compare four models side by side',
    '全局词库文件显示选项': 'Global glossary file visibility',
    '全部就绪': 'All ready',
    '全部替换': 'Replace all',
    '双语行距': 'Bilingual line spacing',
    '双轨对照：OCR / ASR「原文 + 译文」': 'Dual-track comparison: OCR / ASR "Original + Translation"',
    '双轨对照：OCR / ASR「只要原文」': 'Dual-track comparison: OCR / ASR "Original only"',
    '双轨对照：OCR / ASR「只要译文·都在底部」': 'Dual-track comparison: OCR / ASR "Translation only · both at bottom"',
    '双轨对照：OCR / ASR「只要译文」': 'Dual-track comparison: OCR / ASR "Translation only"',
    '只做画面文字识别、不翻译；可选字幕轨/整页，输出 ASS / SRT 原文': 'Recognize on-screen text only, no translation; choose subtitle track or full page; outputs ASS / SRT original',
    '只隐藏词库/词表导航里的 .txt、.json 项；不删除已有文件。勾选后后续自动建库也不再写说明 TXT 与 meta.json。': 'Only hides .txt / .json entries in the glossary/word-list navigation; existing files are not deleted. When checked, future auto-built glossaries also skip the TXT readme and meta.json.',
    '右键菜单仅支持 Windows；当前系统请使用主界面或 启动器 内脚本。': 'The context menu is only supported on Windows; on this system, use the main window or scripts in 启动器.',
    '四款模型并排对比（CSV + 译文对比.txt）': 'Compare four models side by side (CSV + 译文对比.txt)',
    '多语言 ASR：原文识别 + 翻译': 'Multilingual ASR: original recognition + translation',
    '字幕文本为空，仍然保存这一句吗？': 'The subtitle text is empty. Save this line anyway?',
    '导入字幕文件': 'Import subtitle file',
    '已有下载任务在进行。': 'A download task is already running.',
    '帧数请输入数字，例如 24 或 -24': 'Enter a number of frames, e.g. 24 or -24',
    '平移方式': 'Shift mode',
    '应用': 'Apply',
    '应用于': 'Apply to',
    '当前有未保存的修改，先在外部软件打开文件可能导致修改丢失，继续？': 'There are unsaved changes; opening the file in external software may lose them. Continue?',
    '当前有未保存的修改，重新加载将丢弃这些修改，继续？': 'There are unsaved changes; reloading will discard them. Continue?',
    '当前没有检测到加载视频的番名；请先加载视频，或在列表里手动选择。': 'No anime title detected for the loaded video; load a video first or select one manually from the list.',
    '当前番剧': 'Current anime',
    '当前词表为只读预览（文件过大、二进制表格或代码文件），不能直接保存。': 'The current word list is a read-only preview (file too large, binary table, or code file) and cannot be saved directly.',
    '恢复默认': 'Restore defaults',
    '搜索番名 / 全局词表名；点任意一行任意位置即可切换显示/隐藏（Ctrl / Shift 可多选后批量操作）。加载视频后会自动显示当前番剧（★）。': 'Search anime titles / global word-list names; click anywhere on a row to toggle show/hide (Ctrl / Shift for multi-select). The current anime (★) is shown automatically after loading a video.',
    '日文单独（只要日文原文）': 'Japanese only (original only)',
    '时间格式 时:分:秒.百分秒，例如 0:00:00.80 = 0.8 秒（80 毫秒写作 0:00:00.08）': 'Time format H:MM:SS.hundredths, e.g. 0:00:00.80 = 0.8 s (80 ms is written 0:00:00.08)',
    '时间格式不对，请输入 时:分:秒.百分秒，例如 0:00:00.80': 'Invalid time format; enter H:MM:SS.hundredths, e.g. 0:00:00.80',
    '显示大肥鱼伙伴（和艾莉西亚一起玩）': 'Show Big Fat Fish companion (play with Alicia)',
    '显示选中': 'Show selected',
    '替换为': 'Replace with',
    '术语库': 'Glossary',
    '查找': 'Find',
    '查找下一个': 'Find next',
    '模型已全部就绪，无需下载。': 'All models are ready; nothing to download.',
    '正片 ASR：原文识别 + 翻译': 'Main feature ASR: original recognition + translation',
    '没有找到匹配的字幕文本': 'No matching subtitle text found',
    '清除(C)': 'Clear (C)',
    '番剧 / 全局词表': 'Anime / Global word lists',
    '硬字幕 OCR：原文 + 翻译': 'Hard-subtitle OCR: original + translation',
    '硬字幕 OCR：只识别原文': 'Hard-subtitle OCR: original only',
    '类别': 'Category',
    '融合：OCR + ASR 合成一条（原文 + 译文）': 'Fuse: merge OCR + ASR into one track (original + translation)',
    '词库显示': 'Glossary visibility',
    '词表导航': 'Word-list navigation',
    '语音识别转写后接本地翻译；C2 快 / MOSS 准，直接输出双语字幕': 'Speech transcription followed by local translation; C2 is fast / MOSS is accurate, outputs bilingual subtitles directly',
    '请先在列表中选择一项或多项（Ctrl / Shift 可多选）。': 'Select one or more items in the list first (Ctrl / Shift for multi-select).',
    '请先在字幕表中选中至少一行字幕': 'Select at least one subtitle line in the table first',
    '请先在表格里点选要删除的行（可按住 Ctrl / Shift 多选）。': 'Click the rows to delete in the table first (hold Ctrl / Shift for multi-select).',
    '请先在表格里点选要编辑的行（双击行也可以直接编辑）。': 'Click the row to edit in the table first (or double-click a row to edit directly).',
    '请先选择存在的视频文件或文件夹。': 'Select an existing video file or folder first.',
    '请至少勾选一项要下载的内容。': 'Tick at least one item to download.',
    '请输入要查找的内容': 'Enter the text to find',
    '运行时 ffmpeg + llama.cpp（Windows，约 250MB）': 'Runtime ffmpeg + llama.cpp (Windows, approx. 250 MB)',
    '运行时 ffmpeg + llama.cpp（非 Windows 请用系统包管理器安装）': 'Runtime ffmpeg + llama.cpp (on non-Windows, install via your system package manager)',
    '还没有打开视频，无法定位视频文件夹。': 'No video is open yet; cannot locate the video folder.',
    '选择目录': 'Choose folder',
    '选择颜色': 'Choose color',
    '遵循仓库 LICENSE；第三方模型归各自权利人所有。': 'Subject to the repository LICENSE; third-party models belong to their respective owners.',
    '隐藏 TXT / JSON 辅助文件；隐藏后也不再为词库生成无关的 TXT / JSON 文件': 'Hide auxiliary TXT / JSON files; once hidden, no unrelated TXT / JSON files are generated for glossaries either',
    '隐藏选中': 'Hide selected',
    '韩语/英语/日语等：Whisper/Cohere/MOSS 识别，再翻译到目标语言': 'Korean/English/Japanese etc.: recognize with Whisper/Cohere/MOSS, then translate into the target language',
    '预览': 'Preview',
    '预览加载中…': 'Preview loading…',
    '🔍 选择番剧 / 管理全局…': '🔍 Select anime / Manage global…',
    '不显示 TXT / JSON 文件（不再生成 先看我_词库修改.txt / meta.json）': 'Hide TXT / JSON files (also stop generating the glossary readme TXT / meta.json)',
    '输出内容': 'Output content',
    'OCR 语种包': 'OCR language pack',
    '对比方式': 'Comparison mode',
    '适应': 'Fit',
    '打开视频文件夹': 'Open video folder',
    '模型路径与状态': 'Model paths & status',
    'models 目录': 'models folder',
    'FlowOCR 运行时目录': 'FlowOCR runtime folder',
    '必装': 'Required',
    '全部': 'All',
    '当前有效 models：': 'Effective models folder: ',
    '当前有效 flowocr_runtime：': 'Effective flowocr_runtime folder: ',
    '项就绪': 'items ready',
    '目录': 'Folder',
    '中缺失': 'missing',
    '项': 'item(s)',
    '待下载：': 'To download: ',
    'FlowOCR 就绪': 'FlowOCR ready',
    '下载缺失项': 'Download missing',
    '准备就绪': 'Ready',
    '字幕识别与翻译工具': 'Subtitle recognition & translation tool',
    '本地语音识别与硬字幕 OCR，配合本地模型完成翻译，导出 SRT / ASS。': 'Local speech recognition and hard-subtitle OCR, with local models for translation, exporting SRT / ASS.',
    '下载最新版本': 'Download latest release',
    '问题反馈 / Issues': 'Feedback / Issues',
    'GitHub 项目主页': 'GitHub repository',
    '使用文档': 'User guide',
    '模型下载说明': 'Model download guide',
    '番剧和全局词表都可单独显示/隐藏\n未加载视频时点上面搜索选择': 'Anime and global word lists can each be shown/hidden independently.\nWhen no video is loaded, search above to select.',
    '表番术语（整句直译）': 'Mainstream terms (sentence translation)',
    '表番/一般向整句直译术语；仅表番域加载，不会与NSFW混用。列：ja 日文 → zh 译文 → mode 生效方式。': 'Mainstream/general sentence-translation terms; loaded only for the mainstream domain and never mixed with NSFW. Columns: ja Japanese → zh translation → mode.',
    '当前番剧：': 'Current anime: ',
    '（已隐藏）': ' (hidden)',
    '未加载视频 · 已选：': 'No video loaded · selected: ',
    ' 等 %d 部': ' and %d more',
    '未加载视频 · 请手动选择': 'No video loaded · select manually',
    '字幕识别与翻译工具    v0.7.4': 'Subtitle recognition & translation tool    v0.7.3',
    '共 %d 行': '%d rows',
    '共 %d 条': '%d lines',
    ' / 显示 %d 条': ' / showing %d lines',
    '文件：%s    共 %d 条（选中句子可校对，底部导出新文件）': 'File: %s    %d lines (select a line to proofread; export a new file below)',
    '搜索「%s」匹配 %d%s 行（共 %d 行）': 'Search "%s" matched %d%s rows (%d rows total)',
    '（预览前 %d 行，输入关键词可检索全文件）': ' (previewing first %d rows; type a keyword to search the whole file)',
    '，当前只显示前 %d 行': ', showing only the first %d rows',
})

_VARIANTS = None
_REVERSE = None


def _ensure_maps():
    """构建“中文源文案 → 各语言译文集合 / 译文 → 中文源文案”反查表（懒加载）。"""
    global _VARIANTS, _REVERSE
    if _VARIANTS is not None:
        return
    variants = {}
    reverse = {}
    for table in TR.values():
        if not isinstance(table, dict):
            continue
        for src, dst in table.items():
            if not isinstance(src, str) or not isinstance(dst, str):
                continue
            variants.setdefault(src, set()).add(src)
            variants[src].add(dst)
            reverse.setdefault(dst, src)
    _VARIANTS = variants
    _REVERSE = reverse


def all_translations(text):
    """返回一段中文源文案在任意语言下的已收录译文集合，用于跨语言反查内部选项。"""
    if not isinstance(text, str) or not text:
        return {text}
    _ensure_maps()
    out = set(_VARIANTS.get(text) or ())
    out.add(text)
    if _S2T:
        try:
            out.add(_to_traditional(text))
        except Exception:
            pass
    return out


def to_source(text):
    """尽量把任意语言下的已收录译文还原为中文源文案；未知文本原样返回。"""
    if not isinstance(text, str) or not text:
        return text
    _ensure_maps()
    return _REVERSE.get(text, text)
