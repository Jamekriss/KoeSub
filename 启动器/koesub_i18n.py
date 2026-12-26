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
    return text