#If ThickClientManagedApplication Then

#Region EventHandlers

Procedure OnStart()
    If IsBlankString(LaunchParameter) Then
        Return;
    EndIf;
    Reader = New JSONReader;
    Reader.OpenFile(LaunchParameter);
    Request = ReadJSON(Reader);
    Reader.Close();

    Report = New Structure("status,stage", "driver_failed", "connect");
    // The wrapper turns the marks into the seconds of each part: the connection, the form lookup,
    // or each scenario step.
    Report.Insert("timingMarks", New Array);
    Try
        RunCheck(Request, Report);
    Except
        Report.Insert("error", ОбработкаОшибок.ПодробноеПредставлениеОшибки(ИнформацияОбОшибке()));
    EndTry;

    MarkTime(Report, "end");
    SaveReport(Report, Request.result);
EndProcedure

#EndRegion

#Region Private

Procedure RunCheck(Request, Report)
    MarkTime(Report, "connect");
    If Request.Property("clientId") Then
        Application = New TestedApplication("127.0.0.1", Request.port, Request.clientId);
    Else
        Application = New TestedApplication("127.0.0.1", Request.port);
    EndIf;
    Application.Connect();

    If Request.Property("scenarios") And Request.Property("checkpointDir") Then
        RunNavigationScenarios(Application, Request, Report);
        Return;
    EndIf;

    MarkTime(Report, "formLookup");
    Target = OpenedTarget(Application, Request, Report);
    If Target = Undefined Then
        Return;
    EndIf;
    OriginalTarget = Target;
    MessageWindow = TargetWindow(Application, Target, Request);
    If Request.Property("scenarios") Then
        RunScenarios(Application, Target, MessageWindow, Request, Report);
    ElsIf Request.Property("steps") Then
        RunScenario(Application, Target, MessageWindow, Request, Request.steps, Report, Report);
    Else
        Report.status = "invalid_input";
        Report.Insert("error", NStr("en = 'Request must contain steps or scenarios.'; ru = 'Запрос должен содержать steps или scenarios.'"));
        Return;
    EndIf;
    If Request.Property("webLayout") Then
        Target = EnsureLiveTarget(Application, Target, OriginalTarget);
    EndIf;
    If Request.Property("webLayout") And Target <> Undefined
        And (Report.status = "scenario_observed" Or Report.status = "scenarios_observed") Then
        Try
            Snapshot = New Structure("fields,tables,spreadsheets,truncated", New Array, New Array, New Array, False);
            Snapshot.Insert("spreadsheetsTruncated", False);
            Report.Insert("webFormTitle", Target.TitleText);
            CollectItems(Target.GetChildObjects(), Snapshot, Request.webLayout, True);
            Report.Insert("webLayout", Snapshot);
            AppendWebPanelMessages(Snapshot, MessageWindow, Request.webLayout, Report);
        Except
            Report.Insert("webLayoutError", True);
        EndTry;
    EndIf;
EndProcedure

Procedure AppendWebPanelMessages(Snapshot, MessageWindow, Limits, Report)
    Messages = Undefined;
    If Not Report.Property("messages", Messages) Then
        Messages = VisibleMessages(MessageWindow, Report, "afterMessagePanel");
    EndIf;
    PanelMessages = New Array;
    Snapshot.Insert("panelMessages", PanelMessages);
    Snapshot.Insert("panelTruncated", False);
    For Each Text In Messages Do
        If PanelMessages.Count() >= Limits.maxMessages Then
            Snapshot.panelTruncated = True;
            Break;
        EndIf;
        If StrLen(Text) > Limits.maxMessageLength Then
            Snapshot.panelTruncated = True;
        Else
            PanelMessages.Add(Text);
        EndIf;
    EndDo;
EndProcedure

// The requested form once it is shown, activated; Undefined when it is not found or not alone, with
// the status that says so in Report.
Function OpenedTarget(Application, Request, Report)
    Report.stage = "form_lookup";
    TestedFormType = Type("TestedForm");
    If IsBlankString(Request.formTitle) Then
        WaitForNamedForm(Application, Request);
    Else
        Application.WaitForObjectDisplayed(TestedFormType, Request.formTitle, , Request.waitSeconds);
    EndIf;
    If ReadClientError(Application, Report, "form_open_error") Then
        Return Undefined;
    EndIf;

    Forms = FindForms(Application, Request);
    Target = Undefined;
    For Each Candidate In Forms Do
        If NormalizeFormName(Candidate.FormName) = NormalizeFormName(Request.form) Then
            If Target <> Undefined Then
                Report.status = "ambiguous_form";
                Return Undefined;
            EndIf;
            Target = Candidate;
        EndIf;
    EndDo;
    If Target = Undefined Then
        Report.status = "form_not_found";
        Names = New Array;
        Titles = New Array;
        ErrorDialog = Undefined;
        For Each OpenForm In Application.FindObjects(TestedFormType) Do
            Names.Add(OpenForm.FormName);
            Titles.Add(OpenForm.TitleText);
            If ErrorDialog = Undefined And (OpenForm.FormName = "ErrorWindow" Or IsMessageBox(OpenForm.FormName)) Then
                Try
                    ErrorDialog = DescribeDialog(OpenForm);
                Except
                EndTry;
            EndIf;
        EndDo;
        Report.Insert("observedForms", Names);
        Report.Insert("observedTitles", Titles);
        If ErrorDialog <> Undefined Then
            Report.Insert("dialog", ErrorDialog);
        EndIf;
        Return Undefined;
    EndIf;
    Report.Insert("observedForm", Target.FormName);
    Report.Insert("observedTitle", Target.TitleText);
    ActionLimit = Request.waitSeconds * 2;
    If ActionLimit < 15 Then
        ActionLimit = 15;
    EndIf;
    PreviousLimit = SetActionTimeout(Application, ActionLimit);
    Try
        Target.Activate();
    Except
        RestoreActionTimeout(Application, PreviousLimit);
        If Not DismissExtensionInstallPrompt(Application, Target, Request.waitSeconds) Then
            Raise;
        EndIf;
        PreviousLimit = SetActionTimeout(Application, ActionLimit);
        Try
            Target.Activate();
        Except
            RestoreActionTimeout(Application, PreviousLimit);
            Raise;
        EndTry;
    EndTry;
    RestoreActionTimeout(Application, PreviousLimit);
    Return Target;
EndFunction

Function IsExtensionInstallPromptTitle(Title)
    Low = Lower(TrimAll(Title));
    Return StrStartsWith(Low, "установка расширения")
        Or StrFind(Low, "установке расширения") > 0
        Or StrStartsWith(Low, "подключение расширения")
        Or StrFind(Low, "вопрособустановкерасширения") > 0
        Or StrFind(Low, "расширение работы с файлами") > 0
        Or StrFind(Low, "расширения работы с файлами") > 0
        Or StrStartsWith(Low, "install extension")
        Or StrStartsWith(Low, "extension installation")
        Or StrFind(Low, "file system extension") > 0;
EndFunction

Function IsKnownSystemDismissButton(Caption)
    Return Caption = "продолжить без установки"
        Or Caption = "continue without installing"
        Or Caption = "создать рабочее место без установки компоненты"
        Or Caption = "это копия информационной базы"
        Or Caption = "this is a copy of the infobase";
EndFunction

Function DismissExtensionInstallPrompt(Application, Target, WaitSeconds)
    CloseWait = WaitSeconds;
    If CloseWait > 5 Then
        CloseWait = 5;
    EndIf;
    Dialog = RaisedDialog(Application, Target);
    If Dialog = Undefined Or Not IsExtensionInstallPromptTitle(Dialog.TitleText) Then
        Dialog = Undefined;
        For Each Candidate In Application.FindObjects(Type("TestedForm")) Do
            If NormalizeFormName(Candidate.FormName) <> NormalizeFormName(Target.FormName)
                And IsExtensionInstallPromptTitle(Candidate.TitleText) Then
                Dialog = Candidate;
                Break;
            EndIf;
        EndDo;
    EndIf;
    If Dialog <> Undefined Then
        For Each Button In VisibleButtons(Dialog) Do
            Caption = Lower(TrimAll(Button.TitleText));
            If (Caption = "отмена" Or Caption = "закрыть"
                Or Caption = "продолжить без установки"
                Or Caption = "создать рабочее место без установки компоненты"
                Or Caption = "cancel" Or Caption = "close")
                And Button.CurrentEnable() Then
                Button.Click();
                Dialog.WaitForClosing(CloseWait);
                Return True;
            EndIf;
        EndDo;
        Try
            ActiveWindow = Application.GetActiveWindow();
            If ActiveWindow <> Undefined And Not ActiveWindow.IsMain Then
                ActiveWindow.Close();
                Dialog.WaitForClosing(CloseWait);
                Return True;
            EndIf;
        Except
        EndTry;
        Return False;
    EndIf;
    For Each Candidate In Application.FindObjects(Type("TestedForm")) Do
        If NormalizeFormName(Candidate.FormName) <> NormalizeFormName(Target.FormName) Then
            For Each Button In VisibleButtons(Candidate) Do
                Caption = Lower(TrimAll(Button.TitleText));
                If IsKnownSystemDismissButton(Caption) And Button.CurrentEnable() Then
                    Button.Click();
                    Candidate.WaitForClosing(CloseWait);
                    Return True;
                EndIf;
            EndDo;
        EndIf;
    EndDo;
    Try
        ActiveWindow = Application.GetActiveWindow();
        If ActiveWindow <> Undefined And Not ActiveWindow.IsMain
            And IsExtensionInstallPromptTitle(ActiveWindow.Caption) Then
            ActiveWindow.Close();
            Return True;
        EndIf;
    Except
    EndTry;
    Return False;
EndFunction

// Named scenarios in one session of the client. The first one runs on the form the client opened; each
// next one on a new form: the windows the previous scenario left are closed and the launcher opens the
// form again. A scenario that fails is recorded and the next one still runs; only a form that cannot be
// opened again stops the run, and the scenarios after it are reported as not run.
Procedure RunScenarios(Application, Target, MessageWindow, Request, Report)
    Parts = New Array;
    Report.Insert("scenarios", Parts);
    Kept = KeptForms(Application, Request);
    For Index = 0 To Request.scenarios.Count() - 1 Do
        Scenario = Request.scenarios[Index];
        Part = New Structure("name,status,stage", Scenario.name, "scenario_error", "");
        Parts.Add(Part);
        If Index > 0 Then
            MarkTime(Report, "reopen", , , Index + 1);
            Part.status = "reopen_failed";
            Part.stage = "reopen";
            SaveReport(Report, Request.progress);
            Try
                Target = ReopenedTarget(Application, Request, Kept, Part);
                If Target <> Undefined Then
                    MessageWindow = TargetWindow(Application, Target, Request);
                EndIf;
            Except
                Part.Insert("error", ОбработкаОшибок.ПодробноеПредставлениеОшибки(ИнформацияОбОшибке()));
                Target = Undefined;
            EndTry;
            If Target = Undefined Then
                Part.Insert("finished", True);
                For Rest = Index + 1 To Request.scenarios.Count() - 1 Do
                    Skipped = New Structure("name,status,finished,error", Request.scenarios[Rest].name, "not_run",
                        True, NStr("en = 'The form could not be opened again after an earlier scenario.'; ru = 'Форму не удалось открыть заново после предыдущего сценария.'"));
                    Parts.Add(Skipped);
                EndDo;
                Break;
            EndIf;
        EndIf;
        Try
            RunScenario(Application, Target, MessageWindow, Request, Scenario.steps, Part, Report, Index + 1);
        Except
            Part.Insert("error", ОбработкаОшибок.ПодробноеПредставлениеОшибки(ИнформацияОбОшибке()));
        EndTry;
        Part.Insert("finished", True);
    EndDo;
    Report.stage = "scenarios";
    Report.status = "scenarios_observed";
EndProcedure

// The names of the forms open beside the target before the first scenario: the launcher behind it and
// the windows the client showed at its start. They stay open between scenarios.
Function KeptForms(Application, Request)
    Kept = New Array;
    For Each OpenForm In Application.FindObjects(Type("TestedForm")) Do
        Name = NormalizeFormName(OpenForm.FormName);
        If Name <> NormalizeFormName(Request.form) And Kept.Find(Name) = Undefined Then
            Kept.Add(Name);
        EndIf;
    EndDo;
    Return Kept;
EndFunction

Function ReopenedTarget(Application, Request, Kept, Part)
    CloseLeftWindows(Application, Request, Kept);
    Launcher = Undefined;
    For Each OpenForm In Application.FindObjects(Type("TestedForm")) Do
        If NormalizeFormName(OpenForm.FormName) = NormalizeFormName(Request.launcherForm) Then
            Launcher = OpenForm;
        EndIf;
    EndDo;
    If Launcher = Undefined Then
        Raise NStr("en = 'The launcher form that opens the form again is not open.'; ru = 'Форма загрузчика, которая открывает форму заново, не открыта.'");
    EndIf;
    Launcher.Activate();
    Buttons = Launcher.FindObjects(Type("TestedFormButton"), , Request.reopenButton, Request.waitSeconds);
    If Buttons.Count() <> 1 Then
        Raise NStr("en = 'The launcher form has no button that opens the form again.'; ru = 'На форме загрузчика нет кнопки, которая открывает форму заново.'");
    EndIf;
    Buttons[0].Click();
    If ReadClientError(Application, Part, "form_open_error") Then
        Return Undefined;
    EndIf;
    Return OpenedTarget(Application, Request, Part);
EndFunction

Function KeptFormTitles(Application, Kept)
    Titles = New Array;
    For Each OpenForm In Application.FindObjects(Type("TestedForm")) Do
        Name = NormalizeFormName(OpenForm.FormName);
        If Kept.Find(Name) <> Undefined Then
            Title = TrimAll(OpenForm.TitleText);
            If Not IsBlankString(Title) And Titles.Find(Title) = Undefined Then
                Titles.Add(Title);
            EndIf;
        EndIf;
    EndDo;
    Return Titles;
EndFunction

// Named scenarios navigated by URL in a single web client session, without a launcher data processor.
// Each scenario may override form, formTitle and navigationLink; between scenarios the driver closes
// windows left by the previous one, asks the host to capture webForm/screenshot and navigate to the
// next link, and continues even when an individual scenario fails.
Procedure RunNavigationScenarios(Application, Request, Report)
    Parts = New Array;
    Report.Insert("scenarios", Parts);
    FirstReq = ScenarioTargetRequest(Request, Request.scenarios[0]);
    Kept = KeptForms(Application, FirstReq);
    KeptTitles = KeptFormTitles(Application, Kept);
    For Index = 0 To Request.scenarios.Count() - 1 Do
        Scenario = Request.scenarios[Index];
        ScenarioReq = ScenarioTargetRequest(Request, Scenario);
        Part = New Structure("name,status,stage", Scenario.name, "scenario_error", "");
        Parts.Add(Part);
        Target = Undefined;
        MessageWindow = Undefined;
        If Index > 0 Then
            MarkTime(Report, "reopen", , , Index + 1);
            Part.status = "reopen_failed";
            Part.stage = "reopen";
            SaveReport(Report, Request.progress);
            Try
                CloseLeftWindows(Application, Request, Kept, True);
                NavLink = "";
                If ScenarioReq.Property("navigationLink") Then
                    NavLink = ScenarioReq.navigationLink;
                EndIf;
                NavPayload = New Structure("index,navigationLink,form,closeOpenForms,keptTitles",
                    Index, NavLink, ScenarioReq.form, True, KeptTitles);
                RequestHostAction(Request.checkpointDir, "navigate-" + String(Index), NavPayload, Request.waitSeconds, Application);
            Except
                Part.Insert("error", ОбработкаОшибок.ПодробноеПредставлениеОшибки(ИнформацияОбОшибке()));
                Part.Insert("finished", True);
                Continue;
            EndTry;
        EndIf;
        Try
            MarkTime(Report, "formLookup", , , Index + 1);
            Target = OpenedTarget(Application, ScenarioReq, Part);
            If Target <> Undefined Then
                ActionLimit = ScenarioReq.waitSeconds * 2;
                If ActionLimit < 15 Then
                    ActionLimit = 15;
                EndIf;
                PreviousLimit = SetActionTimeout(Application, ActionLimit);
                Try
                    Target.Activate();
                Except
                EndTry;
                RestoreActionTimeout(Application, PreviousLimit);
                MessageWindow = TargetWindow(Application, Target, ScenarioReq);
            EndIf;
        Except
            Part.Insert("error", ОбработкаОшибок.ПодробноеПредставлениеОшибки(ИнформацияОбОшибке()));
            Target = Undefined;
        EndTry;
        OriginalTarget = Target;
        If Target <> Undefined Then
            Try
                RunScenario(Application, Target, MessageWindow, ScenarioReq, Scenario.steps, Part, Report, Index + 1);
            Except
                Part.Insert("error", ОбработкаОшибок.ПодробноеПредставлениеОшибки(ИнформацияОбОшибке()));
            EndTry;
        EndIf;
        CapturePayload = New Structure("index,name,status,form,webFormTitle,webLayoutError",
            Index, Scenario.name, Part.status, ScenarioReq.form, "", False);
        If MessageWindow <> Undefined Then
            Try
                PanelMsgs = VisibleMessages(MessageWindow, Part, "afterMessagePanel");
                If PanelMsgs.Count() > 0 Then
                    Part.Insert("messages", PanelMsgs);
                EndIf;
            Except
            EndTry;
        EndIf;
        If Request.Property("webLayout") Then
            Target = EnsureLiveTarget(Application, Target, OriginalTarget);
        EndIf;
        If Request.Property("webLayout") And Target <> Undefined Then
            Try
                Snapshot = New Structure("fields,tables,spreadsheets,truncated", New Array, New Array, New Array, False);
                Snapshot.Insert("spreadsheetsTruncated", False);
                CapturePayload.webFormTitle = Target.TitleText;
                CollectItems(Target.GetChildObjects(), Snapshot, Request.webLayout, True);
                AppendWebPanelMessages(Snapshot, MessageWindow, Request.webLayout, Part);
                CapturePayload.Insert("webLayout", Snapshot);
            Except
                CapturePayload.webLayoutError = True;
            EndTry;
        EndIf;
        Try
            RequestHostAction(Request.checkpointDir, "capture-" + String(Index), CapturePayload, Request.waitSeconds, Application);
        Except
            Part.Insert("captureError", ОбработкаОшибок.ПодробноеПредставлениеОшибки(ИнформацияОбОшибке()));
        EndTry;
        Part.Insert("finished", True);
    EndDo;
    Report.stage = "scenarios";
    Report.status = "scenarios_observed";
EndProcedure

Function ScenarioTargetRequest(Request, Scenario)
    TargetForm = Request.form;
    If Scenario.Property("form") And Not IsBlankString(Scenario.form) Then
        TargetForm = Scenario.form;
    EndIf;
    TargetTitle = Request.formTitle;
    If Scenario.Property("formTitle") Then
        TargetTitle = Scenario.formTitle;
    EndIf;
    TargetLink = "";
    If Request.Property("navigationLink") And Not IsBlankString(Request.navigationLink) Then
        TargetLink = Request.navigationLink;
    EndIf;
    If Scenario.Property("navigationLink") And Not IsBlankString(Scenario.navigationLink) Then
        TargetLink = Scenario.navigationLink;
    EndIf;
    Copy = New Structure;
    For Each Item In Request Do
        Copy.Insert(Item.Key, Item.Value);
    EndDo;
    Copy.Insert("form", TargetForm);
    Copy.Insert("formTitle", TargetTitle);
    If Not IsBlankString(TargetLink) Then
        Copy.Insert("navigationLink", TargetLink);
    EndIf;
    Return Copy;
EndFunction

// Yield CPU between poll iterations without busy-spinning 100% of a core.
// TestedApplication.FindObjects blocks inside the platform for WaitingTime seconds
// and returns early if WaitName appears (or an empty array when it does not).
Procedure PausePoll(Application, RemainingMs, WaitName = "__edt_bridge_poll_wait__")
    If Application = Undefined Or RemainingMs <= 0 Then
        Return;
    EndIf;
    Try
        Application.FindObjects(Type("TestedForm"), , WaitName, 1);
    Except
    EndTry;
EndProcedure

Function RequestHostActionResult(CheckpointDir, ActionName, Payload, WaitSeconds, Application = Undefined)
    ReadyFile = CheckpointDir + "/" + ActionName + ".ready";
    DoneFile = CheckpointDir + "/" + ActionName + ".done";
    SaveReport(Payload, ReadyFile);
    Limit = WaitSeconds;
    If Limit < 30 Then
        Limit = 30;
    EndIf;
    Deadline = CurrentUniversalDateInMilliseconds() + Limit * 1000;
    While CurrentUniversalDateInMilliseconds() < Deadline Do
        DoneCheck = New File(DoneFile);
        If DoneCheck.Exists() Then
            Reader = New JSONReader;
            Reader.OpenFile(DoneFile);
            Result = ReadJSON(Reader);
            Reader.Close();
            Return Result;
        EndIf;
        PausePoll(Application, Deadline - CurrentUniversalDateInMilliseconds());
    EndDo;
    Raise NStr("en = 'Timed out waiting for host web client action: '; ru = 'Истекло время ожидания действия веб-клиента хоста: '") + ActionName;
EndFunction

Procedure RequestHostAction(CheckpointDir, ActionName, Payload, WaitSeconds, Application = Undefined)
    RequestHostActionResult(CheckpointDir, ActionName, Payload, WaitSeconds, Application);
EndProcedure

Function SetActionTimeout(Application, Seconds)
    Previous = Undefined;
    Try
        Previous = Application.GetMaxActionExecutionTime();
        Application.SetMaxActionExecutionTime(Seconds);
    Except
        Previous = Undefined;
    EndTry;
    Return Previous;
EndFunction

Procedure RestoreActionTimeout(Application, Previous)
    If Previous = Undefined Then
        Return;
    EndIf;
    Try
        Application.SetMaxActionExecutionTime(Previous);
    Except
    EndTry;
EndProcedure

// Closes every window the previous scenario left: the form, a window over it and a form it opened. The
// main window, the start page and a window with a kept form stay. The active window goes first: a
// modal window has to close before the form under it can. Docked non-kept forms inside the main window
// (which has no Window.Close without terminating the client, and TestedForm has no Close method) are
// then closed via their standard FormClose button when present; remaining web-client docked forms are
// closed by the host browser before the next navigation.
Procedure CloseLeftWindows(Application, Request, Kept, DiscardChanges = False)
    ActionLimit = Request.waitSeconds * 2;
    If ActionLimit < 15 Then
        ActionLimit = 15;
    EndIf;
    AllAuxiliaryClosed = False;
    For Round = 1 To 20 Do
        Window = LeftWindow(Application, Kept);
        If Window = Undefined Then
            AllAuxiliaryClosed = True;
            Break;
        EndIf;
        Forms = Window.FindObjects(Type("TestedForm"));
        PreviousLimit = SetActionTimeout(Application, ActionLimit);
        Try
            Window.Close();
        Except
        EndTry;
        RestoreActionTimeout(Application, PreviousLimit);
        For Each OpenForm In Forms Do
            CloseWait = Request.waitSeconds;
            If DiscardChanges And CloseWait > 3 Then
                CloseWait = 3;
            EndIf;
            If Not OpenForm.WaitForClosing(CloseWait) Then
                If DiscardChanges And DismissDiscardDialog(Application, OpenForm, Request.waitSeconds) Then
                    Continue;
                EndIf;
                Detail = OpenForm.FormName;
                Dialog = RaisedDialog(Application, OpenForm);
                If Dialog <> Undefined Then
                    Described = DescribeDialog(Dialog);
                    Detail = Detail + ": " + Described.formName + " " + Described.text;
                EndIf;
                Raise NStr("en = 'A window the previous scenario left did not close: '; ru = 'Окно, оставшееся от предыдущего сценария, не закрылось: '") + Detail;
            EndIf;
        EndDo;
    EndDo;
    If Not AllAuxiliaryClosed Then
        Raise NStr("en = 'The windows the previous scenario left did not close.'; ru = 'Окна, оставшиеся от предыдущего сценария, не закрылись.'");
    EndIf;
    CloseMainWindowForms(Application, Request, Kept, DiscardChanges, ActionLimit);
EndProcedure

Procedure CloseMainWindowForms(Application, Request, Kept, DiscardChanges = False, ActionLimit = 15)
    For Round = 1 To 20 Do
        ClosedAny = False;
        For Each Window In Application.FindObjects(Type("TestedClientApplicationWindow")) Do
            If Not Window.IsMain Or Window.HomePage Then
                Continue;
            EndIf;
            For Each OpenForm In Window.FindObjects(Type("TestedForm")) Do
                If Kept.Find(NormalizeFormName(OpenForm.FormName)) <> Undefined Then
                    Continue;
                EndIf;
                If TryCloseFormByButton(Application, OpenForm, Request, DiscardChanges, ActionLimit) Then
                    ClosedAny = True;
                    Break;
                EndIf;
            EndDo;
            If ClosedAny Then
                Break;
            EndIf;
        EndDo;
        If Not ClosedAny Then
            Return;
        EndIf;
    EndDo;
EndProcedure

Function TryCloseFormByButton(Application, OpenForm, Request, DiscardChanges, ActionLimit)
    CloseNames = New Array;
    CloseNames.Add("ФормаЗакрыть");
    CloseNames.Add("FormClose");
    CloseButton = Undefined;
    For Each ButtonName In CloseNames Do
        Try
            Found = OpenForm.FindObjects(Type("TestedFormButton"), , ButtonName);
        Except
            Found = New Array;
        EndTry;
        For Each Candidate In Found Do
            Try
                If Candidate.CurrentVisible() And Candidate.CurrentEnable() Then
                    CloseButton = Candidate;
                    Break;
                EndIf;
            Except
            EndTry;
        EndDo;
        If CloseButton <> Undefined Then
            Break;
        EndIf;
    EndDo;
    If CloseButton = Undefined Then
        Return False;
    EndIf;
    PreviousLimit = SetActionTimeout(Application, ActionLimit);
    Try
        OpenForm.Activate();
        CloseButton.Click();
    Except
        RestoreActionTimeout(Application, PreviousLimit);
        Return False;
    EndTry;
    RestoreActionTimeout(Application, PreviousLimit);
    CloseWait = Request.waitSeconds;
    If DiscardChanges And CloseWait > 3 Then
        CloseWait = 3;
    EndIf;
    If OpenForm.WaitForClosing(CloseWait) Then
        Return True;
    EndIf;
    If DiscardChanges And DismissDiscardDialog(Application, OpenForm, Request.waitSeconds) Then
        Return True;
    EndIf;
    Return False;
EndFunction

Function DismissDiscardDialog(Application, OpenForm, WaitSeconds)
    Dialog = RaisedDialog(Application, OpenForm);
    If Dialog = Undefined Or Not IsMessageBox(Dialog.FormName) Then
        Return False;
    EndIf;
    For Each Button In VisibleButtons(Dialog) Do
        Caption = Lower(TrimAll(Button.TitleText));
        If Caption = "нет" Or Caption = "no" Or Caption = "не сохранять" Or Caption = "don't save" Then
            If Button.CurrentEnable() Then
                Button.Click();
                Dialog.WaitForClosing(WaitSeconds);
                Return OpenForm.WaitForClosing(WaitSeconds);
            EndIf;
        EndIf;
    EndDo;
    Return False;
EndFunction

Function LeftWindow(Application, Kept)
    Active = Application.GetActiveWindow();
    If Active <> Undefined And IsLeftWindow(Active, Kept) Then
        Return Active;
    EndIf;
    For Each Window In Application.FindObjects(Type("TestedClientApplicationWindow")) Do
        If IsLeftWindow(Window, Kept) Then
            Return Window;
        EndIf;
    EndDo;
    Return Undefined;
EndFunction

Function IsLeftWindow(Window, Kept)
    If Window.IsMain Or Window.HomePage Then
        Return False;
    EndIf;
    Forms = Window.FindObjects(Type("TestedForm"));
    If Forms.Count() = 0 Then
        Return False;
    EndIf;
    For Each OpenForm In Forms Do
        If Kept.Find(NormalizeFormName(OpenForm.FormName)) <> Undefined Then
            Return False;
        EndIf;
    EndDo;
    Return True;
EndFunction

// The forms of the application or a window: those with the requested title, or all of them when the
// request names the form only. The form is then picked by its name either way.
Function FindForms(Owner, Request)
    If IsBlankString(Request.formTitle) Then
        Return Owner.FindObjects(Type("TestedForm"));
    EndIf;
    Return Owner.FindObjects(Type("TestedForm"), Request.formTitle);
EndFunction

// Without a title the form is awaited by its name: the open forms are looked through until one of that
// name is shown or the wait ends. A title would wait for the window instead, and the window of an object
// form adds the object presentation to the title of the form.
Procedure WaitForNamedForm(Application, Request)
    Deadline = CurrentUniversalDateInMilliseconds() + Request.waitSeconds * 1000;
    While CurrentUniversalDateInMilliseconds() < Deadline Do
        For Each Candidate In Application.FindObjects(Type("TestedForm")) Do
            If NormalizeFormName(Candidate.FormName) = NormalizeFormName(Request.form) Then
                Return;
            EndIf;
        EndDo;
        PausePoll(Application, Deadline - CurrentUniversalDateInMilliseconds());
    EndDo;
EndProcedure

Function TargetWindow(Application, Target, Request)
    Window = Application.GetActiveWindow();
    If Window <> Undefined Then
        For Each Candidate In FindForms(Window, Request) Do
            If NormalizeFormName(Candidate.FormName) = NormalizeFormName(Target.FormName) Then
                Return Window;
            EndIf;
        EndDo;
    EndIf;
    Raise NStr("en = 'The active window does not contain the selected form.'; ru = 'Активное окно не содержит выбранную форму.'");
EndFunction

Function FindStepButtons(FormTarget, Step, WaitSeconds = 0)
    Try
        If WaitSeconds > 0 Then
            If Step.Property("button_name") Then
                Return FormTarget.FindObjects(Type("TestedFormButton"), , Step.button_name, WaitSeconds);
            EndIf;
            Return FormTarget.FindObjects(Type("TestedFormButton"), Step.button, , WaitSeconds);
        EndIf;
        If Step.Property("button_name") Then
            Return FormTarget.FindObjects(Type("TestedFormButton"), , Step.button_name);
        EndIf;
        Return FormTarget.FindObjects(Type("TestedFormButton"), Step.button);
    Except
        Return New Array;
    EndTry;
EndFunction

Function ActiveWindowForms(Application)
    Forms = New Array;
    ActiveWin = Undefined;
    Try
        ActiveWin = Application.GetActiveWindow();
    Except
        Return Forms;
    EndTry;
    If ActiveWin = Undefined Then
        Return Forms;
    EndIf;
    If TypeOf(ActiveWin) = Type("TestedForm") Then
        Forms.Add(ActiveWin);
        Return Forms;
    EndIf;
    Try
        For Each Candidate In ActiveWin.FindObjects(Type("TestedForm")) Do
            If TypeOf(Candidate) = Type("TestedForm") Then
                Forms.Add(Candidate);
            EndIf;
        EndDo;
    Except
    EndTry;
    Return Forms;
EndFunction

Function FindButtonsInActiveChildForm(Application, Target, Step, WaitSeconds = 0)
    For Each Candidate In ActiveWindowForms(Application) Do
        If Candidate <> Target And TypeOf(Candidate) = Type("TestedForm") Then
            AltButtons = FindStepButtons(Candidate, Step, WaitSeconds);
            If AltButtons.Count() > 0 Then
                Return New Structure("target,buttons", Candidate, AltButtons);
            EndIf;
        EndIf;
    EndDo;
    Return Undefined;
EndFunction

Function IsLiveTarget(FormTarget)
    If FormTarget = Undefined Then
        Return False;
    EndIf;
    Try
        FormTarget.GetChildObjects();
        Return True;
    Except
        Return False;
    EndTry;
EndFunction

Function IsSystemDialogForm(FormTarget)
    Try
        Name = FormTarget.FormName;
        Return Name = "ErrorWindow" Or IsMessageBox(Name);
    Except
        Return False;
    EndTry;
EndFunction

Function EnsureLiveTarget(Application, Target, OriginalTarget = Undefined)
    If IsLiveTarget(Target) Then
        Return Target;
    EndIf;
    For Each Candidate In ActiveWindowForms(Application) Do
        If Not IsSystemDialogForm(Candidate) And IsLiveTarget(Candidate) Then
            Return Candidate;
        EndIf;
    EndDo;
    If OriginalTarget <> Undefined And IsLiveTarget(OriginalTarget) Then
        Return OriginalTarget;
    EndIf;
    Try
        For Each Candidate In Application.FindObjects(Type("TestedForm")) Do
            If Not IsSystemDialogForm(Candidate) And IsLiveTarget(Candidate) Then
                Return Candidate;
            EndIf;
        EndDo;
    Except
    EndTry;
    Return Target;
EndFunction

Function FormIdentityKey(FormTarget)
    FormName = "";
    Title = "";
    Try
        FormName = NormalizeFormName(FormTarget.FormName);
    Except
        FormName = "";
    EndTry;
    Try
        Title = TrimAll(FormTarget.TitleText);
        If StrEndsWith(Title, "*") Then
            Title = TrimAll(Left(Title, StrLen(Title) - 1));
        EndIf;
    Except
        Title = "";
    EndTry;
    If IsBlankString(FormName) And IsBlankString(Title) Then
        Return "";
    EndIf;
    Return FormName + "|" + Title;
EndFunction

Function OpenFormKeys(Application)
    FormKeys = New Array;
    Try
        For Each Candidate In Application.FindObjects(Type("TestedForm")) Do
            FormKey = FormIdentityKey(Candidate);
            If Not IsBlankString(FormKey) And FormKeys.Find(FormKey) = Undefined Then
                FormKeys.Add(FormKey);
            EndIf;
        EndDo;
    Except
    EndTry;
    Return FormKeys;
EndFunction

Function FormListContainsTarget(Forms, Target)
    If Target = Undefined Then
        Return False;
    EndIf;
    TargetKey = FormIdentityKey(Target);
    For Each Candidate In Forms Do
        If Candidate = Target Then
            Return True;
        EndIf;
        If Not IsBlankString(TargetKey) And FormIdentityKey(Candidate) = TargetKey Then
            Return True;
        EndIf;
    EndDo;
    Return False;
EndFunction

Function ActiveOpenedForm(Application, Target, BeforeKeys)
    ActiveForms = ActiveWindowForms(Application);
    For Each Candidate In ActiveForms Do
        If Candidate <> Target And Not IsSystemDialogForm(Candidate) And IsLiveTarget(Candidate) Then
            FormKey = FormIdentityKey(Candidate);
            If Not IsBlankString(FormKey) And BeforeKeys.Find(FormKey) = Undefined Then
                Return Candidate;
            EndIf;
        EndIf;
    EndDo;
    Try
        For Each Candidate In Application.FindObjects(Type("TestedForm")) Do
            If Candidate <> Target And Not IsSystemDialogForm(Candidate) And IsLiveTarget(Candidate) Then
                FormKey = FormIdentityKey(Candidate);
                If Not IsBlankString(FormKey) And BeforeKeys.Find(FormKey) = Undefined Then
                    Return Candidate;
                EndIf;
            EndIf;
        EndDo;
    Except
    EndTry;
    If ActiveForms.Count() > 0 And Not FormListContainsTarget(ActiveForms, Target) Then
        For Each Candidate In ActiveForms Do
            If Candidate <> Target And Not IsSystemDialogForm(Candidate) And IsLiveTarget(Candidate) Then
                Return Candidate;
            EndIf;
        EndDo;
    EndIf;
    Return Undefined;
EndFunction

// Plays Steps on the form. Report gets the status and the observations of the scenario; Root is the report
// of the whole run, which carries the timing marks and is saved as the progress before each step. A single
// scenario passes its report as both; a named scenario passes its number for the marks.
Procedure RunScenario(Application, Target, MessageWindow, Request, Steps, Report, Root, ScenarioNumber = Undefined)
    OriginalTarget = Target;
    Observations = New Array;
    Report.Insert("observations", Observations);
    BeforeMessages = New Array;
    AfterMessages = New Array;
    For Each Step In Steps Do
        Target = EnsureLiveTarget(Application, Target, OriginalTarget);
        Report.status = "scenario_error";
        Report.stage = Step.action;
        Report.Insert("step", Observations.Count() + 1);
        MarkTime(Root, "step", Report.step, Step.action, ScenarioNumber);
        SaveReport(Root, Request.progress);
        Observation = New Structure("action", Step.action);
        If Step.action = "click" Then
            Buttons = FindStepButtons(Target, Step, 0);
            If Buttons.Count() = 0 Then
                ChildHit = FindButtonsInActiveChildForm(Application, Target, Step, 0);
                If ChildHit <> Undefined Then
                    Target = ChildHit.target;
                    Buttons = ChildHit.buttons;
                EndIf;
            EndIf;
            If Buttons.Count() = 0 Then
                ChildForm = Undefined;
                Try
                    ChildForm = RaisedDialog(Application, Target);
                Except
                    ChildForm = Undefined;
                EndTry;
                If ChildForm <> Undefined And TypeOf(ChildForm) = Type("TestedForm") And DescribeDialog(ChildForm).kind = "form" Then
                    AltButtons = FindStepButtons(ChildForm, Step, Request.waitSeconds);
                    If AltButtons.Count() > 0 Then
                        Target = ChildForm;
                        Buttons = AltButtons;
                    EndIf;
                Else
                    Buttons = FindStepButtons(Target, Step, Request.waitSeconds);
                    If Buttons.Count() = 0 Then
                        ChildHit = FindButtonsInActiveChildForm(Application, Target, Step, 0);
                        If ChildHit <> Undefined Then
                            Target = ChildHit.target;
                            Buttons = ChildHit.buttons;
                        EndIf;
                    EndIf;
                EndIf;
            EndIf;
            If Buttons.Count() > 1 Then
                Report.Insert("matchedButtons", DescribeButtons(Buttons, Request));
                Raise NStr("en = 'The button selector matches several buttons; press one of matchedButtons by button_name.'; ru = 'Селектор кнопки соответствует нескольким кнопкам; нажмите одну из matchedButtons по button_name.'");
            ElsIf Buttons.Count() = 0 Then
                PageHit = FindMatchingPageForButtonStep(Target, Step);
                If PageHit <> Undefined Then
                    Report.Insert("matchedPage", New Structure("name,title", PageHit.name, PageHit.title));
                    Report.Insert("hint", StrTemplate(
                        "Use {""action"": ""select_page"", ""name"": ""%1""} (or ""title"": ""%2"") to switch to this FormGroup/Page tab.",
                        PageHit.name, PageHit.title));
                    SelectorLabel = ?(Step.Property("button_name"), Step.button_name, Step.button);
                    Raise StrTemplate(
                        NStr("en = 'Element ""%1"" is a FormGroup/Page tab (name=""%2"", title=""%3""), not a button. Use action ""select_page"" to switch pages.'; ru = 'Элемент ""%1"" является страницей FormGroup/Page (name=""%2"", title=""%3""), а не кнопкой. Используйте действие ""select_page"" для переключения вкладок.'"),
                        SelectorLabel, PageHit.name, PageHit.title);
                EndIf;
                Report.Insert("observedButtons", ObservedButtons(Target, Request));
                Raise NStr("en = 'The button selector matches no button; observedButtons lists the buttons of the form.'; ru = 'Селектор кнопки не соответствует ни одной кнопке; observedButtons перечисляет кнопки формы.'");
            EndIf;
            Button = Buttons[0];
            If Not Button.CurrentVisible() Or Not Button.CurrentEnable() Then
                Raise NStr("en = 'The selected button is unavailable.'; ru = 'Выбранная кнопка недоступна.'");
            EndIf;
            ObserveMessages = NeedsMessageObservation(Steps, Observations.Count());
            If ObserveMessages Or Step.Property("expect_warning") Then
                BeforeMessages = VisibleMessages(MessageWindow, Report, "beforeMessagePanel");
            EndIf;
            BeforeForms = OpenFormKeys(Application);
            Button.Click();
            If ReadClientError(Application, Report, "command_error") Then
                CollectDiagnosticMessages(MessageWindow, Report);
                Return;
            EndIf;
            If Step.Property("expect_error_dialog") Then
                If Not CloseExpectedErrorDialog(Application, Target, Step.expect_error_dialog, Observation, Request, Report) Then
                    CollectDiagnosticMessages(MessageWindow, Report);
                    Return;
                EndIf;
                Target = EnsureLiveTarget(Application, Target, OriginalTarget);
                Try
                    Target.Activate();
                Except
                EndTry;
            ElsIf Step.Property("expect_warning") Then
                If Not ObserveExpectedWarning(Application, Target, MessageWindow, BeforeMessages,
                    Step.expect_warning, Observation, Request, Report) Then
                    CollectDiagnosticMessages(MessageWindow, Report);
                    Return;
                EndIf;
                If Observation.Property("warningDialog") Then
                    Target = EnsureLiveTarget(Application, Target, OriginalTarget);
                    Try
                        Target.Activate();
                    Except
                    EndTry;
                EndIf;
            ElsIf Step.Property("expect_question") Then
                If Not AnswerExpectedQuestion(Application, Target, Step.expect_question, Observation, Request, Report) Then
                    CollectDiagnosticMessages(MessageWindow, Report);
                    Return;
                EndIf;
                If ReadClientError(Application, Report, "command_error") Then
                    CollectDiagnosticMessages(MessageWindow, Report);
                    Return;
                EndIf;
                If UnexpectedDialog(Application, Target, Report) Then
                    CollectDiagnosticMessages(MessageWindow, Report);
                    Return;
                EndIf;
                Target = EnsureLiveTarget(Application, Target, OriginalTarget);
                Try
                    Target.Activate();
                Except
                EndTry;
            ElsIf UnexpectedDialog(Application, Target, Report) Then
                If DismissExtensionInstallPrompt(Application, Target, Request.waitSeconds) Then
                    Report.Delete("dialog");
                    Target = EnsureLiveTarget(Application, Target, OriginalTarget);
                    Try
                        Target.Activate();
                    Except
                    EndTry;
                Else
                    // A window over the form stops the next step anyway; its text tells what the solution did.
                    CollectDiagnosticMessages(MessageWindow, Report);
                    Return;
                EndIf;
            EndIf;
            Target = EnsureLiveTarget(Application, Target, OriginalTarget);
            ActiveChild = ActiveOpenedForm(Application, Target, BeforeForms);
            If ActiveChild <> Undefined Then
                Target = ActiveChild;
            EndIf;
            If ObserveMessages Then
                AfterMessages = VisibleMessages(MessageWindow, Report, "afterMessagePanel");
            EndIf;
            Observation.Insert("completed", True);
        ElsIf Step.action = "select_page" Then
            AllPages = CollectFormPages(Target);
            MatchedPages = MatchFormPages(AllPages, Step);
            If MatchedPages.Count() = 0 Then
                Report.Insert("observedPages", DescribeFormPages(AllPages));
                Raise NStr("en = 'The page selector matches no FormGroup/Page; observedPages lists the pages of the form.'; ru = 'Селектор страницы не соответствует ни одной странице FormGroup/Page; observedPages перечисляет страницы формы.'");
            ElsIf MatchedPages.Count() > 1 Then
                Report.Insert("matchedPages", DescribeFormPages(MatchedPages));
                Raise NStr("en = 'The page selector matches several pages; select one of matchedPages by name.'; ru = 'Селектор страницы соответствует нескольким страницам; выберите одну из matchedPages по имени name.'");
            EndIf;
            ActivateFormPage(MatchedPages[0]);
            Observation.Insert("completed", True);
        ElsIf Step.action = "assert_messages" Then
            Observation.Insert("before", BeforeMessages);
            Observation.Insert("actual", AfterMessages);
        ElsIf Step.action = "read_form" Then
            DismissExtensionInstallPrompt(Application, Target, Request.waitSeconds);
            Observation.Insert("actual", ReadForm(Target, Request));
        Else
            Tables = New Array;
            Try
                If Step.action = "assert_table" Or Step.action = "read_table" Or Step.action = "assert_table_size" Then
                    // A form table is an object of its own type, not a field: both are looked for in turn, the
                    // same way for every step that takes a table.
                    Fields = FindFieldOrTable(Target, Step.field, Tables, Request);
                Else
                    Fields = Target.FindObjects(Type("TestedFormField"), , Step.field, Request.waitSeconds);
                EndIf;
            Except
                Fields = New Array;
            EndTry;
            If Tables.Count() = 0 And Fields.Count() = 0 Then
                For Each Candidate In ActiveWindowForms(Application) Do
                    If Candidate <> Target And TypeOf(Candidate) = Type("TestedForm") Then
                        AltTables = New Array;
                        Try
                            If Step.action = "assert_table" Or Step.action = "read_table" Or Step.action = "assert_table_size" Then
                                AltFields = FindFieldOrTable(Candidate, Step.field, AltTables, Request);
                            Else
                                AltFields = Candidate.FindObjects(Type("TestedFormField"), , Step.field);
                            EndIf;
                        Except
                            AltFields = New Array;
                        EndTry;
                        If AltTables.Count() > 0 Or AltFields.Count() > 0 Then
                            Target = Candidate;
                            Tables = AltTables;
                            Fields = AltFields;
                            Break;
                        EndIf;
                    EndIf;
                EndDo;
            EndIf;
            If Tables.Count() = 1 Then
                // An assertion compares a complete table; a read returns what fits and says so.
                FormTable = ReadFormTable(Tables[0], Request, Step.action = "read_table");
                If Step.action = "assert_table_size" Then
                    // The size of a form table: its rows and its visible columns.
                    Observation.Insert("actual", New Structure("rows,columns", FormTable.rows.Count(),
                        FormTable.columns.Count()));
                Else
                    Observation.Insert("actual", FormTable.rows);
                    Observation.Insert("columns", FormTable.columns);
                    Observation.Insert("truncated", FormTable.truncated);
                    If FormTable.Property("tailRows") And FormTable.tailRows.Count() > 0 Then
                        Observation.Insert("tailRows", FormTable.tailRows);
                    EndIf;
                EndIf;
            ElsIf Tables.Count() > 1 Then
                Observed = ObservedFields(Target, Request);
                Report.Insert("observedFields", Observed);
                FieldSummary = ObservedFieldNamesSummary(Observed);
                Raise NStr("en = 'The table selector must match exactly one field or form table.'; ru = 'Селектор таблицы должен соответствовать ровно одному полю или таблице формы.'")
                    + ?(IsBlankString(FieldSummary), "", " Available fields: " + FieldSummary);
            Else
                If Fields.Count() <> 1 Then
                    // The names of fields that appear only when the form opens are not in any source.
                    Observed = ObservedFields(Target, Request);
                    Report.Insert("observedFields", Observed);
                    FieldSummary = ObservedFieldNamesSummary(Observed);
                    If Fields.Count() > 1 Then
                        Report.Insert("matchedFields", DescribeFields(Fields));
                        Raise NStr("en = 'The field selector matches several fields; matchedFields lists them.'; ru = 'Селектор поля соответствует нескольким полям; matchedFields перечисляет их.'")
                            + ?(IsBlankString(FieldSummary), "", " Available fields: " + FieldSummary);
                    EndIf;
                    Raise NStr("en = 'The field selector must match exactly one field.'; ru = 'Селектор поля должен соответствовать ровно одному полю.'")
                        + ?(IsBlankString(FieldSummary), "", " Available fields: " + FieldSummary);
                EndIf;
                Field = Fields[0];
                If Not Field.CurrentVisible() Then
                    Raise NStr("en = 'The selected field is not visible.'; ru = 'Выбранное поле не отображается.'");
                EndIf;
                If Step.action = "input" Then
                    OwnerTable = FindContainingFormTable(Target, Field);
                    TableRowStarted = False;
                    InputDone = False;
                    Try
                        ApplyFieldInput(Field, Step);
                        InputDone = True;
                    Except
                        Failure = ОбработкаОшибок.КраткоеПредставлениеОшибки(ИнформацияОбОшибке());
                        If OwnerTable <> Undefined Then
                            TableRowStarted = PrepareTableRowForInput(OwnerTable);
                            Try
                                ApplyFieldInput(Field, Step);
                                InputDone = True;
                            Except
                                Failure = ОбработкаОшибок.КраткоеПредставлениеОшибки(ИнформацияОбОшибке());
                            EndTry;
                        EndIf;
                        If Not InputDone Then
                            If Step.text = "" Then
                                Raise StrTemplate(
                                    NStr("en = 'Failed to clear field %1 (type: %2): %3'; ru = 'Не удалось очистить поле %1 (тип: %2): %3'"),
                                    Field.Name,
                                    String(Field.Type),
                                    Failure);
                            Else
                                Raise StrTemplate(
                                    NStr("en = 'Failed to enter text into field %1 (type: %2): %3'; ru = 'Не удалось ввести текст в поле %1 (тип: %2): %3'"),
                                    Field.Name,
                                    String(Field.Type),
                                    Failure);
                            EndIf;
                        EndIf;
                    EndTry;
                    Try
                        Target.GotoNextItem();
                    Except
                    EndTry;
                    If TableRowStarted And OwnerTable <> Undefined Then
                        Try
                            OwnerTable.EndEditRow(False);
                        Except
                        EndTry;
                    EndIf;
                    Observation.Insert("completed", True);
                ElsIf Step.action = "assert_field" Then
                    Observation.Insert("actual", ClampText(Field.GetDataPresentation()));
                Else
                    If Field.Type <> FormFieldType.SpreadsheetDocumentField Then
                        Raise NStr("en = 'The selected field is not a spreadsheet document.'; ru = 'Выбранное поле не является табличным документом.'");
                    EndIf;
                    If Step.action = "assert_cell" Then
                        Observation.Insert("actual", ClampText(Field.GetAreaText(Step.cell)));
                    ElsIf Step.action = "assert_table_size" Then
                        Size = New Structure("rows,columns", Field.GetDocumentDataAreaVerticalSize(),
                            Field.GetDocumentDataAreaHorizontalSize());
                        Observation.Insert("actual", Size);
                    ElsIf Step.action = "assert_table" Then
                        Observation.Insert("actual", ReadTable(Field, Request));
                    ElsIf Step.action = "read_table" Then
                        Sheet = ReadSheet(Field, Request);
                        Observation.Insert("actual", Sheet.rows);
                        Observation.Insert("truncated", Sheet.truncated);
                        Observation.Insert("totalRows", Sheet.totalRows);
                        If Sheet.tailRows.Count() > 0 Then
                            Observation.Insert("tailRows", Sheet.tailRows);
                        EndIf;
                    EndIf;
                EndIf;
            EndIf;
        EndIf;
        If ReadClientError(Application, Report, "command_error") Then
            Return;
        EndIf;
        Observations.Add(Observation);
    EndDo;
    Report.status = "scenario_observed";
EndProcedure

Procedure CollectDiagnosticMessages(MessageWindow, Report)
    If MessageWindow = Undefined Then
        Return;
    EndIf;
    Try
        DiagnosticMessages = VisibleMessages(MessageWindow, Report, "afterMessagePanel");
        If DiagnosticMessages.Count() > 0 Then
            Report.Insert("messages", DiagnosticMessages);
        EndIf;
    Except
    EndTry;
EndProcedure

Procedure ApplyFieldInput(Field, Step)
    Field.Activate();
    If Step.text = "" Then
        Field.Clear();
    Else
        Field.InputText(Step.text);
        If Step.Property("choose") And Step.choose = True Then
            Try
                Field.ChooseFromList(Step.text);
            Except
            EndTry;
        EndIf;
    EndIf;
EndProcedure

Function FindContainingFormTable(Target, Field)
    Try
        Current = Field.Parent;
        Depth = 0;
        While Current <> Undefined And Depth < 16 Do
            If TypeOf(Current) = Type("TestedFormTable") Then
                Return Current;
            EndIf;
            Current = Current.Parent;
            Depth = Depth + 1;
        EndDo;
    Except
    EndTry;
    Try
        Return FindTableContainingFieldName(Target.GetChildObjects(), Field.Name, Undefined);
    Except
        Return Undefined;
    EndTry;
EndFunction

Function FindTableContainingFieldName(Items, FieldName, CurrentTable)
    For Each Item In Items Do
        ItemType = TypeOf(Item);
        If ItemType = Type("TestedFormTable") Then
            Found = FindTableContainingFieldName(Item.GetChildObjects(), FieldName, Item);
            If Found <> Undefined Then
                Return Found;
            EndIf;
        ElsIf ItemType = Type("TestedFormGroup") Then
            Found = FindTableContainingFieldName(Item.GetChildObjects(), FieldName, CurrentTable);
            If Found <> Undefined Then
                Return Found;
            EndIf;
        ElsIf ItemType = Type("TestedFormField") And CurrentTable <> Undefined And Item.Name = FieldName Then
            Return CurrentTable;
        EndIf;
    EndDo;
    Return Undefined;
EndFunction

Function PrepareTableRowForInput(FormTable)
    Try
        FormTable.Activate();
    Except
    EndTry;
    Try
        FormTable.ChangeRow();
        Return True;
    Except
    EndTry;
    Try
        FormTable.GotoFirstRow();
        FormTable.ChangeRow();
        Return True;
    Except
    EndTry;
    Try
        FormTable.AddRow();
        Return True;
    Except
    EndTry;
    Return False;
EndFunction

Function NeedsMessageObservation(Steps, ClickIndex)
    For Index = ClickIndex + 1 To Steps.Count() - 1 Do
        Action = Steps[Index].action;
        If Action = "assert_messages" Then
            Return True;
        ElsIf Action = "click" Or Action = "input" Then
            Return False;
        EndIf;
    EndDo;
    Return False;
EndFunction

Function CloseExpectedErrorDialog(Application, Target, ExpectedText, Observation, Request, Report)
    Report.stage = "expected_error_dialog";
    Deadline = CurrentUniversalDateInMilliseconds() + Request.waitSeconds * 1000;
    Dialog = Undefined;
    While True Do
        Window = Application.GetActiveWindow();
        If Window <> Undefined Then
            For Each Candidate In Window.FindObjects(Type("TestedForm")) Do
                If Candidate.FormName = "ErrorWindow" Then
                    If Dialog <> Undefined And Dialog <> Candidate Then
                        Raise NStr("en = 'The error dialog is ambiguous.'; ru = 'Найдено несколько диалогов ошибки.'");
                    EndIf;
                    Dialog = Candidate;
                EndIf;
            EndDo;
        EndIf;
        If Dialog = Undefined Then
            Candidate = RaisedDialog(Application, Target);
            If Candidate <> Undefined And (Candidate.FormName = "ErrorWindow" Or IsMessageBox(Candidate.FormName)) Then
                Dialog = Candidate;
            EndIf;
        EndIf;
        If Dialog <> Undefined Or CurrentUniversalDateInMilliseconds() >= Deadline Then
            Break;
        EndIf;
        PausePoll(Application, Deadline - CurrentUniversalDateInMilliseconds(), "ErrorWindow");
    EndDo;
    If Dialog = Undefined Then
        Raise NStr("en = 'The expected native error dialog was not found.'; ru = 'Ожидаемый штатный диалог ошибки не найден.'");
    EndIf;
    ActualText = "";
    If Dialog.FormName = "ErrorWindow" Then
        Try
            Texts = Dialog.FindObjects(Type("TestedFormDecoration"), , "ErrorInfo", Request.waitSeconds);
            If Texts.Count() = 1 Then
                ActualText = Texts[0].TitleText;
            EndIf;
        Except
        EndTry;
    EndIf;
    If IsBlankString(ActualText) Then
        ActualText = DescribeDialog(Dialog).text;
    EndIf;
    If IsBlankString(ActualText) Then
        Raise NStr("en = 'The error dialog text was not found.'; ru = 'Текст диалога ошибки не найден.'");
    EndIf;
    Report.Insert("errorDialog", ActualText);
    Report.Insert("expectedErrorDialog", ExpectedText);
    If Not DialogTextMatches(ActualText, ExpectedText) Then
        Report.status = "assertion_failed";
        Report.Insert("dialog", DescribeDialog(Dialog));
        Return False;
    EndIf;
    Button = Undefined;
    If Dialog.FormName = "ErrorWindow" Then
        Try
            Buttons = Dialog.FindObjects(Type("TestedFormButton"), , "OK", Request.waitSeconds);
            If Buttons.Count() = 1 Then
                Button = Buttons[0];
            EndIf;
        Except
        EndTry;
    EndIf;
    If Button = Undefined Then
        Visible = VisibleButtons(Dialog);
        For Each CandidateButton In Visible Do
            AnswerKey = QuestionAnswerKey(CandidateButton.TitleText);
            If AnswerKey = "ok" Or AnswerKey = "close" Then
                Button = CandidateButton;
                Break;
            EndIf;
        EndDo;
        If Button = Undefined And Visible.Count() = 1 Then
            Button = Visible[0];
        EndIf;
    EndIf;
    If Button = Undefined Then
        Raise NStr("en = 'The error dialog OK button was not found.'; ru = 'Кнопка OK диалога ошибки не найдена.'");
    EndIf;
    If Not Button.CurrentVisible() Or Not Button.CurrentEnable() Then
        Raise NStr("en = 'The error dialog OK button is unavailable.'; ru = 'Кнопка OK диалога ошибки недоступна.'");
    EndIf;
    Button.Click();
    If Not Dialog.WaitForClosing(Request.waitSeconds) Then
        Raise NStr("en = 'The error dialog did not close.'; ru = 'Диалог ошибки не закрылся.'");
    EndIf;
    Observation.Insert("errorDialog", ActualText);
    Observation.Insert("dialogClosed", True);
    Return True;
EndFunction

Function ObserveExpectedWarning(Application, Target, MessageWindow, Before, ExpectedText, Observation, Request, Report)
    Report.stage = "expected_warning";
    Report.Insert("expectedWarning", ExpectedText);
    Deadline = CurrentUniversalDateInMilliseconds() + Request.waitSeconds * 1000;
    While True Do
        Dialog = RaisedDialog(Application, Target);
        If Dialog <> Undefined Then
            Return CloseExpectedWarning(Dialog, ExpectedText, Observation, Request, Report);
        EndIf;
        Messages = VisibleMessages(MessageWindow, Report, "afterMessagePanel");
        StartIndex = NewMessageOffset(Before, Messages);
        For Index = StartIndex To Messages.Count() - 1 Do
            If DialogTextMatches(Messages[Index], ExpectedText) Then
                Observation.Insert("warningPanel", New Structure("before,actual", Before, Messages));
                Return True;
            EndIf;
        EndDo;
        If CurrentUniversalDateInMilliseconds() >= Deadline Then
            Report.status = "assertion_failed";
            Report.Insert("warningPanel", New Structure("before,actual", Before, Messages));
            Return False;
        EndIf;
        PausePoll(Application, Deadline - CurrentUniversalDateInMilliseconds());
    EndDo;
EndFunction

// The earlier messages are either a prefix of the current panel or were cleared by the click.
Function NewMessageOffset(Before, Messages)
    If Before.Count() > Messages.Count() Then
        Return 0;
    EndIf;
    For Index = 0 To Before.Count() - 1 Do
        If Not ExactWarningText(Messages[Index], Before[Index]) Then
            Return 0;
        EndIf;
    EndDo;
    Return Before.Count();
EndFunction

Function ExactWarningText(Actual, Expected)
    If Actual = "" And Expected = "" Then
        Return True;
    EndIf;
    Return StrLen(Actual) = StrLen(Expected) And StrFind(Actual, Expected) = 1;
EndFunction

Function CloseExpectedWarning(Dialog, ExpectedText, Observation, Request, Report)
    Described = DescribeDialog(Dialog);
    If Described.kind <> "warning" Then
        Report.status = "unexpected_dialog";
        Report.Insert("dialog", Described);
        Return False;
    EndIf;
    Report.Insert("warningDialog", Described.text);
    If Not DialogTextMatches(Described.text, ExpectedText) Then
        Report.status = "assertion_failed";
        Return False;
    EndIf;
    Buttons = VisibleButtons(Dialog);
    If Buttons.Count() <> 1 Then
        Raise NStr("en = 'The warning window must have exactly one button.'; ru = 'В окне предупреждения должна быть ровно одна кнопка.'");
    EndIf;
    Button = Buttons[0];
    If Not Button.CurrentEnable() Then
        Raise NStr("en = 'The warning window button is unavailable.'; ru = 'Кнопка окна предупреждения недоступна.'");
    EndIf;
    Button.Click();
    If Not Dialog.WaitForClosing(Request.waitSeconds) Then
        Raise NStr("en = 'The warning window did not close.'; ru = 'Окно предупреждения не закрылось.'");
    EndIf;
    Observation.Insert("warningDialog", Described.text);
    Observation.Insert("dialogClosed", True);
    Return True;
EndFunction

Function NormalizeLineBreaks(Text)
    Return StrReplace(StrReplace(Text, Chars.CR + Chars.LF, Chars.LF), Chars.CR, Chars.LF);
EndFunction

Function NormalizeDialogText(Text)
    Normalized = NormalizeLineBreaks(Text);
    Normalized = StrReplace(Normalized, Chars.NBSp, " ");
    Normalized = StrReplace(Normalized, Char(8239), " ");
    Return Normalized;
EndFunction

Function DialogTextMatches(ActualText, ExpectedSpec)
    ActualNorm = NormalizeDialogText(ActualText);
    If TypeOf(ExpectedSpec) = Type("Structure") Then
        If ExpectedSpec.Property("text") Then
            Return ExactWarningText(ActualNorm, NormalizeDialogText(ExpectedSpec.text));
        EndIf;
        Return StrFind(ActualNorm, NormalizeDialogText(ExpectedSpec.contains)) > 0;
    EndIf;
    Return ExactWarningText(ActualNorm, NormalizeDialogText(ExpectedSpec));
EndFunction

Function QuestionTextMatches(ActualText, ExpectedQuestion)
    ActualNorm = NormalizeDialogText(ActualText);
    If ExpectedQuestion.Property("text") Then
        Return ExactWarningText(ActualNorm, NormalizeDialogText(ExpectedQuestion.text));
    EndIf;
    ExpectedSub = NormalizeDialogText(ExpectedQuestion.contains);
    Return StrFind(ActualNorm, ExpectedSub) > 0;
EndFunction

Function QuestionMismatchError(ActualText, ExpectedQuestion, Buttons)
    If ExpectedQuestion.Property("text") Then
        Want = NStr("en = 'exact text '; ru = 'точное совпадение '") + """" + ExpectedQuestion.text + """";
    Else
        Want = NStr("en = 'substring '; ru = 'подстрока '") + """" + ExpectedQuestion.contains + """";
    EndIf;
    Message = NStr("en = 'Question dialog text did not match expectation; stopped before answering. Expected '; ru = 'Текст окна вопроса не совпал с ожидаемым; сценарий остановлен до выбора ответа. Ожидалось: '")
        + Want + NStr("en = ', actual: '; ru = ', фактически: '") + """" + ActualText + """.";
    If Buttons.Count() > 0 Then
        Message = Message + NStr("en = ' Available buttons: '; ru = ' Доступные кнопки: '") + StrConcat(Buttons, ", ") + ".";
    EndIf;
    Return Message;
EndFunction

Function QuestionAnswerKey(Text)
    Low = Lower(TrimAll(Text));
    If Low = "yes" Or Low = "да" Then
        Return "yes";
    ElsIf Low = "no" Or Low = "нет" Then
        Return "no";
    ElsIf Low = "ok" Or Low = "ок" Then
        Return "ok";
    ElsIf Low = "cancel" Or Low = "отмена" Then
        Return "cancel";
    ElsIf Low = "abort" Or Low = "прервать" Then
        Return "abort";
    ElsIf Low = "retry" Or Low = "повторить" Then
        Return "retry";
    ElsIf Low = "ignore" Or Low = "пропустить" Then
        Return "ignore";
    EndIf;
    Return Low;
EndFunction

Function IsQuestionCloseAnswer(Text)
    Low = Lower(TrimAll(Text));
    Return Low = "close" Or Low = "закрыть";
EndFunction

Function FindQuestionButtons(Dialog, RequestedAnswer)
    WantKey = QuestionAnswerKey(RequestedAnswer);
    Matched = New Array;
    For Each Button In VisibleButtons(Dialog) Do
        If QuestionAnswerKey(Button.TitleText) = WantKey Then
            Matched.Add(Button);
        EndIf;
    EndDo;
    Return Matched;
EndFunction

Function TryWebQuestionDialog(Application, ExpectedQuestion, Observation, Request, Report)
    ActionName = "question-" + Format(CurrentUniversalDateInMilliseconds(), "NG=") + "-" + Format(Report.step, "NG=");
    Payload = New Structure("expectQuestion", ExpectedQuestion);
    WebResult = RequestHostActionResult(Request.webActionDir, ActionName, Payload, Request.waitSeconds, Application);
    If WebResult = Undefined Or TypeOf(WebResult) <> Type("Structure") Then
        Report.status = "driver_failed";
        Report.Insert("error", NStr("en = 'The web client host returned an invalid question dialog result.'; ru = 'Хост веб-клиента вернул некорректный результат обработки окна вопроса.'"));
        Return False;
    EndIf;
    If WebResult.Property("questionDialog") Then
        Report.Insert("questionDialog", WebResult.questionDialog);
    EndIf;
    If WebResult.Property("questionButtons") Then
        Report.Insert("questionButtons", WebResult.questionButtons);
    EndIf;
    If WebResult.Property("dialog") Then
        Report.Insert("dialog", WebResult.dialog);
    EndIf;
    If WebResult.Property("ok") And WebResult.ok = True Then
        If Not WebResult.Property("questionDialog") Or Not WebResult.Property("questionAnswer") Then
            Report.status = "driver_failed";
            Report.Insert("error", NStr("en = 'The web client host returned an incomplete question dialog result.'; ru = 'Хост веб-клиента вернул неполный результат обработки окна вопроса.'"));
            Return False;
        EndIf;
        Observation.Insert("questionDialog", WebResult.questionDialog);
        If WebResult.Property("questionButtons") Then
            Observation.Insert("questionButtons", WebResult.questionButtons);
        EndIf;
        Observation.Insert("questionAnswer", WebResult.questionAnswer);
        If WebResult.Property("questionAction") Then
            Observation.Insert("questionAction", WebResult.questionAction);
        EndIf;
        Observation.Insert("dialogClosed", True);
        Return True;
    EndIf;
    If WebResult.Property("status") Then
        Report.status = WebResult.status;
    Else
        Report.status = "assertion_failed";
    EndIf;
    If WebResult.Property("error") Then
        Report.Insert("error", WebResult.error);
    EndIf;
    Return False;
EndFunction

Function AnswerExpectedQuestion(Application, Target, ExpectedQuestion, Observation, Request, Report)
    Report.stage = "expected_question";
    Report.Insert("expectedQuestion", ExpectedQuestion);
    Deadline = CurrentUniversalDateInMilliseconds() + Request.waitSeconds * 1000;
    Dialog = Undefined;
    While True Do
        Dialog = RaisedDialog(Application, Target);
        If Dialog <> Undefined Or CurrentUniversalDateInMilliseconds() >= Deadline Then
            Break;
        EndIf;
        PausePoll(Application, Deadline - CurrentUniversalDateInMilliseconds());
    EndDo;
    If Dialog = Undefined Then
        If Request.Property("webActionDir") Then
            Return TryWebQuestionDialog(Application, ExpectedQuestion, Observation, Request, Report);
        EndIf;
        Report.status = "assertion_failed";
        Report.Insert("error", NStr("en = 'The expected question dialog did not appear.'; ru = 'Ожидаемое окно вопроса не появилось.'"));
        Return False;
    EndIf;
    Described = DescribeDialog(Dialog);
    If Not IsMessageBox(Dialog.FormName) Then
        Report.status = "unexpected_dialog";
        Report.Insert("dialog", Described);
        Return False;
    EndIf;
    ActualText = Described.text;
    Report.Insert("questionDialog", ActualText);
    Report.Insert("questionButtons", Described.buttons);
    If Not QuestionTextMatches(ActualText, ExpectedQuestion) Then
        Report.status = "assertion_failed";
        Report.Insert("dialog", Described);
        Report.Insert("error", QuestionMismatchError(ActualText, ExpectedQuestion, Described.buttons));
        Return False;
    EndIf;
    RequestedAnswer = TrimAll(ExpectedQuestion.answer);
    If IsQuestionCloseAnswer(RequestedAnswer) Then
        Closed = False;
        ActiveWindow = Application.GetActiveWindow();
        If ActiveWindow <> Undefined And Not ActiveWindow.IsMain Then
            Try
                ActiveWindow.Close();
                Closed = Dialog.WaitForClosing(Request.waitSeconds);
            Except
                Closed = False;
            EndTry;
        EndIf;
        If Not Closed And Request.Property("webActionDir") Then
            Return TryWebQuestionDialog(Application, ExpectedQuestion, Observation, Request, Report);
        EndIf;
        If Not Closed Then
            CloseButtons = FindQuestionButtons(Dialog, RequestedAnswer);
            If CloseButtons.Count() = 1 And CloseButtons[0].CurrentEnable() Then
                CloseButtons[0].Click();
                Closed = Dialog.WaitForClosing(Request.waitSeconds);
            EndIf;
        EndIf;
        If Not Closed Then
            Report.Insert("dialog", Described);
            Raise NStr("en = 'The question dialog did not close.'; ru = 'Окно вопроса не закрылось.'");
        EndIf;
        Observation.Insert("questionDialog", ActualText);
        Observation.Insert("questionButtons", Described.buttons);
        Observation.Insert("questionAnswer", "close");
        Observation.Insert("questionAction", "close");
        Observation.Insert("dialogClosed", True);
        Return True;
    EndIf;
    Matched = FindQuestionButtons(Dialog, RequestedAnswer);
    If Matched.Count() = 0 Then
        Report.Insert("dialog", Described);
        Raise NStr("en = 'The requested answer button was not found in the question dialog: '; ru = 'Запрошенная кнопка ответа не найдена в окне вопроса: '")
            + RequestedAnswer + " (" + StrConcat(Described.buttons, ", ") + ")";
    ElsIf Matched.Count() > 1 Then
        Report.Insert("dialog", Described);
        Raise NStr("en = 'The requested answer matches several buttons in the question dialog: '; ru = 'Запрошенный ответ соответствует нескольким кнопкам окна вопроса: '")
            + RequestedAnswer;
    EndIf;
    ChosenButton = Matched[0];
    If Not ChosenButton.CurrentEnable() Then
        Report.Insert("dialog", Described);
        Raise NStr("en = 'The requested answer button in the question dialog is unavailable: '; ru = 'Запрошенная кнопка ответа в окне вопроса недоступна: '")
            + ChosenButton.TitleText;
    EndIf;
    ActualAnswer = ChosenButton.TitleText;
    ChosenButton.Click();
    If Not Dialog.WaitForClosing(Request.waitSeconds) Then
        Report.Insert("dialog", Described);
        Raise NStr("en = 'The question dialog did not close after pressing the answer button.'; ru = 'Окно вопроса не закрылось после нажатия кнопки ответа.'");
    EndIf;
    Observation.Insert("questionDialog", ActualText);
    Observation.Insert("questionButtons", Described.buttons);
    Observation.Insert("questionAnswer", ActualAnswer);
    Observation.Insert("questionAction", "button");
    Observation.Insert("dialogClosed", True);
    Return True;
EndFunction

Function UnexpectedDialog(Application, Target, Report)
    Dialog = RaisedDialog(Application, Target);
    If Dialog = Undefined Then
        Return False;
    EndIf;
    Described = DescribeDialog(Dialog);
    If Described.kind = "form" Then
        // A regular form the click opened is the result of the command, not a window over the form.
        Return False;
    EndIf;
    Report.status = "unexpected_dialog";
    Report.Insert("dialog", Described);
    Return True;
EndFunction

// The window a click raised over the form: a form of the active window when the selected form is not
// in it. Undefined while the selected form is active.
Function RaisedDialog(Application, Target)
    Window = Application.GetActiveWindow();
    If Window = Undefined Then
        Return Undefined;
    EndIf;
    TargetName = "";
    If Target <> Undefined Then
        Try
            TargetName = NormalizeFormName(Target.FormName);
        Except
            TargetName = "";
        EndTry;
    EndIf;
    Dialog = Undefined;
    For Each Candidate In Window.FindObjects(Type("TestedForm")) Do
        If Not IsBlankString(TargetName) And NormalizeFormName(Candidate.FormName) = TargetName Then
            Return Undefined;
        EndIf;
        If Dialog = Undefined Then
            Dialog = Candidate;
        EndIf;
    EndDo;
    Return Dialog;
EndFunction

// A system window over the form: the error window, or MessageBox for ShowMessageBox and
// ShowQueryBox. MessageBox keeps ten buttons and shows only the ones the call asked for, and a
// decoration without a title answers its own name, so the text is read from its one decoration.
Function DescribeDialog(Dialog)
    Kind = "form";
    TextItem = "";
    If Dialog.FormName = "ErrorWindow" Then
        Kind = "error";
        TextItem = "ErrorInfo";
    ElsIf IsMessageBox(Dialog.FormName) Then
        Kind = "warning";
        TextItem = "Message";
    EndIf;
    Buttons = New Array;
    For Each Button In VisibleButtons(Dialog) Do
        Buttons.Add(Button.TitleText);
    EndDo;
    If Kind = "warning" And Buttons.Count() > 1 Then
        Kind = "question";
    EndIf;
    Text = "";
    If Not IsBlankString(TextItem) Then
        Texts = Dialog.FindObjects(Type("TestedFormDecoration"), , TextItem);
        If Texts.Count() = 1 Then
            Text = Texts[0].TitleText;
        EndIf;
    EndIf;
    If Kind <> "form" And IsBlankString(Text) Then
        FallbackTexts = New Array;
        For Each Decoration In Dialog.FindObjects(Type("TestedFormDecoration")) Do
            DecoName = TestedObjectName(Decoration);
            DecoTitle = Decoration.TitleText;
            If Decoration.CurrentVisible() And Not IsBlankString(DecoTitle) And DecoTitle <> DecoName Then
                FallbackTexts.Add(DecoTitle);
            EndIf;
        EndDo;
        If FallbackTexts.Count() = 0 Then
            For Each DlgField In Dialog.FindObjects(Type("TestedFormField")) Do
                If DlgField.CurrentVisible() Then
                    FieldText = "";
                    Try
                        FieldText = DlgField.Presentation;
                    Except
                        FieldText = "";
                    EndTry;
                    If IsBlankString(FieldText) Then
                        Try
                            FieldText = DlgField.TitleText;
                        Except
                            FieldText = "";
                        EndTry;
                    EndIf;
                    If Not IsBlankString(FieldText) And FieldText <> TestedObjectName(DlgField) Then
                        FallbackTexts.Add(FieldText);
                    EndIf;
                EndIf;
            EndDo;
        EndIf;
        If FallbackTexts.Count() = 0 Then
            Try
                DlgTitle = Dialog.TitleText;
                If Not IsBlankString(DlgTitle) And DlgTitle <> Dialog.FormName Then
                    FallbackTexts.Add(DlgTitle);
                EndIf;
            Except
            EndTry;
        EndIf;
        If FallbackTexts.Count() > 0 Then
            Text = StrConcat(FallbackTexts, Chars.LF);
        EndIf;
    EndIf;
    Described = New Structure("kind,formName,text,buttons", Kind, Dialog.FormName, Text, Buttons);
    If Kind <> "form" And IsBlankString(Text) Then
        // The text sits elsewhere in this window: its decorations tell the caller where.
        Decorations = New Array;
        For Each Decoration In Dialog.FindObjects(Type("TestedFormDecoration")) Do
            Decorations.Add(New Structure("name,title", TestedObjectName(Decoration), Decoration.TitleText));
        EndDo;
        Described.Insert("decorations", Decorations);
    EndIf;
    Return Described;
EndFunction

// MessageBox, or MessageBox followed by a number: a box raised from an object form is numbered.
Function IsMessageBox(FormName)
    If Not StrStartsWith(FormName, "MessageBox") Then
        Return False;
    EndIf;
    Suffix = Mid(FormName, StrLen("MessageBox") + 1);
    For Position = 1 To StrLen(Suffix) Do
        If StrFind("0123456789", Mid(Suffix, Position, 1)) = 0 Then
            Return False;
        EndIf;
    EndDo;
    Return True;
EndFunction

Function ObservedFieldNamesSummary(Observed)
    If TypeOf(Observed) <> Type("Structure") Or Not Observed.Property("fields") Then
        Return "";
    EndIf;
    Names = New Array;
    For Each Entry In Observed.fields Do
        If Names.Count() >= 30 Then
            Break;
        EndIf;
        If TypeOf(Entry) = Type("Structure") And Entry.Property("name") Then
            If Entry.Property("visible") And Entry.visible = False Then
                Continue;
            EndIf;
            FieldName = TrimAll(String(Entry.name));
            If Not IsBlankString(FieldName) And Names.Find(FieldName) = Undefined Then
                Names.Add(FieldName);
            EndIf;
        EndIf;
    EndDo;
    If Names.Count() = 0 Then
        Return "";
    EndIf;
    Suffix = ?(Observed.fields.Count() > Names.Count(), ", ...", "");
    Return StrConcat(Names, ", ") + Suffix;
EndFunction

Function TestedObjectName(TestedObject)
    Try
        Return TestedObject.Name;
    Except
        Return "";
    EndTry;
EndFunction

// Version 8.5 exposes form-header chrome buttons ("ФормаИзменитьФорму", "ФормаСправка") as visible
// TestedFormButton entries inside MessageBox windows; exclude them so a single-button warning box
// is classified as "warning" rather than a multi-button "question".
Function IsDialogChromeButton(Button)
    BtnName = Lower(TrimAll(TestedObjectName(Button)));
    BtnTitle = Lower(TrimAll(Button.TitleText));
    If BtnName = "формаизменитьформу" Or BtnName = "формасправка"
            Or BtnName = "formcustomizeform" Or BtnName = "formhelp"
            Or BtnTitle = "формаизменитьформу" Or BtnTitle = "формасправка"
            Or BtnTitle = "formcustomizeform" Or BtnTitle = "formhelp" Then
        Return True;
    EndIf;
    Return False;
EndFunction

Function VisibleButtons(Dialog)
    Buttons = New Array;
    For Each Button In Dialog.FindObjects(Type("TestedFormButton")) Do
        If Button.CurrentVisible() And Not IsDialogChromeButton(Button) Then
            Buttons.Add(Button);
        EndIf;
    EndDo;
    Return Buttons;
EndFunction

Function ReadTable(Field, Request)
    RowCount = Field.GetDocumentDataAreaVerticalSize();
    ColumnCount = Field.GetDocumentDataAreaHorizontalSize();
    If RowCount > Request.maxRows Or ColumnCount > Request.maxColumns Then
        Raise NStr("en = 'The spreadsheet exceeds the scenario observation limit.'; ru = 'Табличный документ превышает предел размера для проверки сценария.'");
    EndIf;
    Rows = New Array;
    For Row = 1 To RowCount Do
        Cells = New Array;
        For Column = 1 To ColumnCount Do
            Cells.Add(Field.GetAreaText("R" + String(Row) + "C" + String(Column)));
        EndDo;
        Rows.Add(Cells);
    EndDo;
    Return Rows;
EndFunction

// The fields and form tables the test client sees on the form, for a selector that matched none or several:
// name, title, kind, visibility and availability. The visible ones come first, then the hidden ones, up to
// the observation limit; total says how many there are.
Function ObservedFields(Target, Request)
    Visible = New Array;
    Hidden = New Array;
    CollectFields(Target.GetChildObjects(), Visible, Hidden);
    Listed = New Array;
    For Each Field In Visible Do
        If Listed.Count() < Request.maxListed Then
            Listed.Add(Field);
        EndIf;
    EndDo;
    For Each Field In Hidden Do
        If Listed.Count() < Request.maxListed Then
            Listed.Add(Field);
        EndIf;
    EndDo;
    Return New Structure("fields,total", Listed, Visible.Count() + Hidden.Count());
EndFunction

// The buttons a caption matched: name, title, visibility and availability.
Function DescribeButtons(Buttons, Request)
    Described = New Array;
    For Each Button In Buttons Do
        If Described.Count() >= Request.maxListed Then
            Break;
        EndIf;
        Described.Add(New Structure("name,title,visible,enabled", TestedObjectName(Button), Button.TitleText,
            Button.CurrentVisible(), Button.CurrentEnable()));
    EndDo;
    Return Described;
EndFunction

// The buttons of the form for a caption that matched none: the visible ones first, up to the limit.
Function ObservedButtons(Target, Request)
    Visible = New Array;
    Hidden = New Array;
    For Each Button In Target.FindObjects(Type("TestedFormButton")) Do
        If Button.CurrentVisible() Then
            Visible.Add(Button);
        Else
            Hidden.Add(Button);
        EndIf;
    EndDo;
    For Each Button In Hidden Do
        Visible.Add(Button);
    EndDo;
    Return New Structure("buttons,total", DescribeButtons(Visible, Request), Visible.Count());
EndFunction

// The fields a name matched, as observedFields describes a field.
Function DescribeFields(Fields)
    Described = New Array;
    For Each Item In Fields Do
        Described.Add(New Structure("name,title,kind,visible,enabled", Item.Name, Item.TitleText, String(Item.Type),
            Item.CurrentVisible(), Item.CurrentEnable()));
    EndDo;
    Return Described;
EndFunction

Procedure CollectFields(Items, Visible, Hidden)
    For Each Item In Items Do
        ItemType = TypeOf(Item);
        If ItemType = Type("TestedFormField") Or ItemType = Type("TestedFormTable") Then
            Kind = "FormTable";
            If ItemType = Type("TestedFormField") Then
                Kind = String(Item.Type);
            EndIf;
            Field = New Structure("name,title,kind,visible,enabled", Item.Name, Item.TitleText, Kind,
                Item.CurrentVisible(), Item.CurrentEnable());
            If Field.visible Then
                Visible.Add(Field);
            Else
                Hidden.Add(Field);
            EndIf;
        EndIf;
        If ItemType = Type("TestedFormGroup") Or ItemType = Type("TestedFormTable") Then
            CollectFields(Item.GetChildObjects(), Visible, Hidden);
        EndIf;
    EndDo;
EndProcedure

// A field or a form table of this name. A form table is an object of its own type. The field is awaited
// in short waits and the form table is looked for between them, so a form table is taken as soon as it is
// drawn, while a field drawn late is still awaited for the whole wait. The form tables found go to
// Tables, the fields found are returned.
Function FindFieldOrTable(Target, Name, Tables, Request)
    Deadline = CurrentUniversalDateInMilliseconds() + Request.waitSeconds * 1000;
    While True Do
        Fields = Target.FindObjects(Type("TestedFormField"), , Name, 1);
        If Fields.Count() > 0 Then
            Return Fields;
        EndIf;
        For Each Found In Target.FindObjects(Type("TestedFormTable"), , Name) Do
            Tables.Add(Found);
        EndDo;
        If Tables.Count() > 0 Or CurrentUniversalDateInMilliseconds() >= Deadline Then
            Return Fields;
        EndIf;
    EndDo;
EndFunction

// Clamp a text value to the scenario observation limit (4096 chars) so long field presentations
// (e.g. generated JSON in a multiline textbox) mark truncated=True instead of failing validation.
Function ClampText(Text, State = Undefined, MaxLength = 4096)
    Value = String(Text);
    If StrLen(Value) > MaxLength Then
        If State <> Undefined Then
            State.truncated = True;
        EndIf;
        Return Left(Value, MaxLength);
    EndIf;
    Return Value;
EndFunction

Procedure ClampRowCells(Cells, State, MaxLength = 4096)
    For Index = 0 To Cells.Count() - 1 Do
        If StrLen(Cells[Index]) > MaxLength Then
            Cells[Index] = Left(Cells[Index], MaxLength);
            If State <> Undefined Then
                State.truncated = True;
            EndIf;
        EndIf;
    EndDo;
EndProcedure

// The values of the whole form as the test client sees them: every visible field with its name,
// title and presentation, every form table by rows and columns, every spreadsheet field as a table.
// The test client sees form items only, so an attribute without an item on the form is not read.
// What does not fit the observation limits is left out, and truncated says so.
Function ReadForm(Target, Request)
    Result = New Structure("fields,tables,spreadsheets,truncated", New Array, New Array, New Array, False);
    CollectItems(Target.GetChildObjects(), Result, Request);
    Return Result;
EndFunction

Procedure CollectItems(Items, Result, Request, WebLayout = False)
    For Each Item In Items Do
        If Result.fields.Count() + Result.tables.Count() + Result.spreadsheets.Count() >= Request.maxItems Then
            Result.truncated = True;
            Return;
        EndIf;
        ItemType = TypeOf(Item);
        If ItemType = Type("TestedFormTable") Then
            If Item.CurrentVisible() Then
                If WebLayout Then
                    Columns = New Array;
                    State = New Structure("truncated", False);
                    CollectColumns(Item.GetChildObjects(), Columns, Request, True, State);
                    FormTable = New Structure("columns", Columns);
                Else
                    MaxCells = ?(Request.Property("webLayout"), 80, Undefined);
                    FormTable = ReadFormTable(Item, Request, True, 50, MaxCells);
                    FormTable.Delete("tailRows");
                EndIf;
                FormTable.Insert("name", Item.Name);
                FormTable.Insert("title", Item.TitleText);
                Result.tables.Add(FormTable);
            EndIf;
        ElsIf ItemType = Type("TestedFormField") Then
            If Not Item.CurrentVisible() Then
                Continue;
            EndIf;
            IsSheet = Item.Type = FormFieldType.SpreadsheetDocumentField;
            If IsSheet Then
                If WebLayout Then
                    If Result.spreadsheets.Count() >= Request.sheets.maxFields Then
                        Result.spreadsheetsTruncated = True;
                        Continue;
                    EndIf;
                    Sheet = ReadSheet(Item, Request.sheets);
                Else
                    Sheet = ReadSheet(Item, Request);
                EndIf;
                Sheet.Delete("totalRows");
                Sheet.Delete("tailRows");
                Sheet.Insert("name", Item.Name);
                Sheet.Insert("title", Item.TitleText);
                Result.spreadsheets.Add(Sheet);
            ElsIf Not WebLayout Then
                Field = New Structure("name,title", ClampText(Item.Name, Result), ClampText(Item.TitleText, Result));
                Try
                    Field.Insert("presentation", ClampText(Item.GetDataPresentation(), Result));
                Except
                    Field.Insert("error", ClampText(ОбработкаОшибок.КраткоеПредставлениеОшибки(ИнформацияОбОшибке()), Result));
                EndTry;
                Result.fields.Add(Field);
            EndIf;
        ElsIf ItemType = Type("TestedFormGroup") Then
            If Item.CurrentVisible() Then
                CollectItems(Item.GetChildObjects(), Result, Request, WebLayout);
            EndIf;
        EndIf;
    EndDo;
EndProcedure

// A spreadsheet field for a read: the rectangle up to the observation limits, and whether it was cut.
Function ReadSheet(Field, Request)
    RowCount = Field.GetDocumentDataAreaVerticalSize();
    ColumnCount = Field.GetDocumentDataAreaHorizontalSize();
    Truncated = RowCount > Request.maxRows Or ColumnCount > Request.maxColumns;
    MaxCellLength = 0;
    If Request.Property("maxCellLength") Then
        MaxCellLength = Request.maxCellLength;
    EndIf;
    Rows = New Array;
    For Row = 1 To Min(RowCount, Request.maxRows) Do
        Cells = New Array;
        For Column = 1 To Min(ColumnCount, Request.maxColumns) Do
            CellText = Field.GetAreaText("R" + String(Row) + "C" + String(Column));
            If MaxCellLength > 0 And StrLen(CellText) > MaxCellLength Then
                Truncated = True;
                CellText = "";
            ElsIf StrLen(CellText) > 4096 Then
                Truncated = True;
                CellText = Left(CellText, 4096);
            EndIf;
            Cells.Add(CellText);
        EndDo;
        Rows.Add(Cells);
    EndDo;
    TailRows = New Array;
    If RowCount > Request.maxRows Then
        StartTail = Max(Request.maxRows + 1, RowCount - 4);
        For Row = StartTail To RowCount Do
            Cells = New Array;
            For Column = 1 To Min(ColumnCount, Request.maxColumns) Do
                CellText = Field.GetAreaText("R" + String(Row) + "C" + String(Column));
                If MaxCellLength > 0 And StrLen(CellText) > MaxCellLength Then
                    CellText = "";
                ElsIf StrLen(CellText) > 4096 Then
                    CellText = Left(CellText, 4096);
                EndIf;
                Cells.Add(CellText);
            EndDo;
            TailRows.Add(Cells);
        EndDo;
    EndIf;
    Return New Structure("rows,truncated,totalRows,tailRows", Rows, Truncated, RowCount, TailRows);
EndFunction

// A form table read row by row through the test client. The columns are its visible fields, and a cell is
// read by the column item name. The cursor goes down from the first row until a move fails. The end and an
// empty table are told from a failure by the last row: a failed move counts as the end only when the last
// row, reached with GotoLastRow, carries the cells read last. An empty table accepts GotoFirstRow but has no
// row to read, and its last row cannot be read either. Any other failure is raised, so a broken read never
// looks like a short table. Truncate cuts a table that exceeds the observation limits instead of failing;
// an assertion compares complete tables only.
Function ReadFormTable(FormTable, Request, Truncate, RowLimit = Undefined, MaxCells = Undefined)
    EffectiveMaxRows = ?(RowLimit = Undefined Or RowLimit > Request.maxRows, Request.maxRows, RowLimit);
    State = New Structure("truncated", False);
    Columns = New Array;
    CollectColumns(FormTable.GetChildObjects(), Columns, Request, Truncate, State);
    If MaxCells <> Undefined And Columns.Count() > 0 Then
        CellRowLimit = Int(MaxCells / Columns.Count());
        If CellRowLimit < 2 Then
            CellRowLimit = 2;
        EndIf;
        If CellRowLimit < EffectiveMaxRows Then
            EffectiveMaxRows = CellRowLimit;
        EndIf;
    EndIf;
    Rows = New Array;
    Try
        FormTable.GotoFirstRow();
        Cells = RowCells(FormTable, Columns, True);
    Except
        Failure = ОбработкаОшибок.КраткоеПредставлениеОшибки(ИнформацияОбОшибке());
        If LastRowReadable(FormTable, Columns) Then
            Raise NStr("en = 'The form table has rows, but its first row cannot be read: '; ru = 'В таблице формы есть строки, но первую прочитать не удалось: '") + Failure;
        EndIf;
        Return New Structure("columns,rows,truncated", Columns, Rows, State.truncated);
    EndTry;
    While True Do
        ClampRowCells(Cells, State);
        Rows.Add(Cells);
        Try
            FormTable.GotoNextRow();
        Except
            Failure = ОбработкаОшибок.КраткоеПредставлениеОшибки(ИнформацияОбОшибке());
            FormTable.GotoLastRow();
            If Not SameCells(RowCells(FormTable, Columns, False), Cells) Then
                Raise NStr("en = 'The form table read stopped before its last row: '; ru = 'Чтение таблицы формы прервалось до последней строки: '") + Failure;
            EndIf;
            Break;
        EndTry;
        If Rows.Count() >= EffectiveMaxRows Then
            If Not Truncate Then
                Raise NStr("en = 'The form table exceeds the scenario observation limit.'; ru = 'Таблица формы превышает предел размера для проверки сценария.'");
            EndIf;
            State.truncated = True;
            Break;
        EndIf;
        Cells = RowCells(FormTable, Columns, False);
    EndDo;
    TailRows = New Array;
    If State.truncated And MaxCells = Undefined Then
        Try
            FormTable.GotoLastRow();
            ReversedTail = New Array;
            TailCount = 0;
            While TailCount < 5 Do
                TailCells = RowCells(FormTable, Columns, False);
                ClampRowCells(TailCells, State);
                If Rows.Count() > 0 And SameCells(TailCells, Rows[Rows.Count() - 1]) Then
                    Break;
                EndIf;
                ReversedTail.Add(TailCells);
                TailCount = TailCount + 1;
                If TailCount >= 5 Then
                    Break;
                EndIf;
                Try
                    FormTable.GotoPreviousRow();
                Except
                    Break;
                EndTry;
            EndDo;
            TailIndex = ReversedTail.Count() - 1;
            While TailIndex >= 0 Do
                TailRows.Add(ReversedTail[TailIndex]);
                TailIndex = TailIndex - 1;
            EndDo;
        Except
        EndTry;
    EndIf;
    Return New Structure("columns,rows,truncated,tailRows", Columns, Rows, State.truncated, TailRows);
EndFunction

Function CollectFormPages(FormTarget)
    Pages = New Array;
    Try
        CollectFormPagesFromItems(FormTarget.GetChildObjects(), Undefined, Pages);
    Except
    EndTry;
    Return Pages;
EndFunction

Procedure CollectFormPagesFromItems(Items, ParentGroup, Pages)
    For Each Item In Items Do
        If TypeOf(Item) = Type("TestedFormGroup") Then
            IsPage = False;
            Try
                If Item.Type = FormGroupType.Page Then
                    IsPage = True;
                EndIf;
            Except
            EndTry;
            If Not IsPage And ParentGroup <> Undefined Then
                Try
                    If ParentGroup.Type = FormGroupType.Pages Then
                        IsPage = True;
                    EndIf;
                Except
                EndTry;
            EndIf;
            If IsPage Then
                PageTitle = "";
                Try
                    PageTitle = Item.TitleText;
                Except
                    Try
                        PageTitle = Item.Title;
                    Except
                    EndTry;
                EndTry;
                Pages.Add(New Structure("page,parent,name,title", Item, ParentGroup, Item.Name, PageTitle));
            EndIf;
            Try
                CollectFormPagesFromItems(Item.GetChildObjects(), Item, Pages);
            Except
            EndTry;
        EndIf;
    EndDo;
EndProcedure

Function MatchFormPages(Pages, Step)
    Matched = New Array;
    WantName = ?(Step.Property("name"), Step.name, Undefined);
    WantTitle = ?(Step.Property("title"), Step.title, Undefined);
    For Each Entry In Pages Do
        If WantName <> Undefined Then
            If Entry.name = WantName Then
                Matched.Add(Entry);
            EndIf;
        ElsIf WantTitle <> Undefined Then
            If Entry.title = WantTitle Then
                Matched.Add(Entry);
            EndIf;
        EndIf;
    EndDo;
    If Matched.Count() = 0 And WantName <> Undefined Then
        LowerWant = Lower(WantName);
        For Each Entry In Pages Do
            If Lower(Entry.name) = LowerWant Then
                Matched.Add(Entry);
            EndIf;
        EndDo;
    EndIf;
    Return Matched;
EndFunction

Function FindMatchingPageForButtonStep(FormTarget, Step)
    Pages = CollectFormPages(FormTarget);
    WantName = ?(Step.Property("button_name"), Step.button_name, Undefined);
    WantCaption = ?(Step.Property("button"), Step.button, Undefined);
    For Each Entry In Pages Do
        If WantName <> Undefined And Lower(Entry.name) = Lower(WantName) Then
            Return Entry;
        EndIf;
        If WantCaption <> Undefined And (Entry.title = WantCaption Or Entry.name = WantCaption) Then
            Return Entry;
        EndIf;
    EndDo;
    Return Undefined;
EndFunction

Function DescribeFormPages(Pages)
    Out = New Array;
    For Each Entry In Pages Do
        Out.Add(New Structure("name,title", Entry.name, Entry.title));
    EndDo;
    Return Out;
EndFunction

Procedure ActivateFormPage(PageEntry)
    Switched = False;
    ParentGroup = PageEntry.parent;
    If ParentGroup = Undefined Then
        Try
            ParentGroup = PageEntry.page.Parent;
        Except
            ParentGroup = Undefined;
        EndTry;
    EndIf;
    If ParentGroup <> Undefined Then
        Try
            ParentGroup.CurrentPage = PageEntry.page;
            Switched = True;
        Except
        EndTry;
    EndIf;
    If Not Switched Then
        Try
            PageEntry.page.Activate();
            Switched = True;
        Except
            Failure = ОбработкаОшибок.КраткоеПредставлениеОшибки(ИнформацияОбОшибке());
            Raise StrTemplate(
                NStr("en = 'Failed to activate page ""%1"": %2'; ru = 'Не удалось переключить страницу ""%1"": %2'"),
                PageEntry.name, Failure);
        EndTry;
    EndIf;
EndProcedure

Function LastRowReadable(FormTable, Columns)
    Try
        FormTable.GotoLastRow();
        For Each Column In Columns Do
            Try
                FormTable.GetCellText(Column.name);
                Return True;
            Except
            EndTry;
        EndDo;
        Return Columns.Count() = 0;
    Except
        Return False;
    EndTry;
EndFunction

Function RowCells(FormTable, Columns, RequireReadable = False)
    Cells = New Array;
    Readable = 0;
    FirstError = "";
    For Each Column In Columns Do
        Try
            Cells.Add(FormTable.GetCellText(Column.name));
            Readable = Readable + 1;
        Except
            Cells.Add("");
            If IsBlankString(FirstError) Then
                FirstError = ОбработкаОшибок.КраткоеПредставлениеОшибки(ИнформацияОбОшибке());
            EndIf;
        EndTry;
    EndDo;
    If RequireReadable And Columns.Count() > 0 And Readable = 0 Then
        Raise FirstError;
    EndIf;
    Return Cells;
EndFunction

Function SameCells(First, Second)
    If First.Count() <> Second.Count() Then
        Return False;
    EndIf;
    For Index = 0 To First.Count() - 1 Do
        If First[Index] <> Second[Index] Then
            Return False;
        EndIf;
    EndDo;
    Return True;
EndFunction

Procedure CollectColumns(Items, Columns, Request, Truncate, State)
    For Each Item In Items Do
        If TypeOf(Item) = Type("TestedFormField") Then
            If Item.CurrentVisible() Then
                If Columns.Count() >= Request.maxColumns Then
                    If Not Truncate Then
                        Raise NStr("en = 'The form table exceeds the scenario observation limit.'; ru = 'Таблица формы превышает предел размера для проверки сценария.'");
                    EndIf;
                    State.truncated = True;
                    Return;
                EndIf;
                Columns.Add(New Structure("name,title", Item.Name, Item.TitleText));
            EndIf;
        ElsIf TypeOf(Item) = Type("TestedFormGroup") Then
            If Item.CurrentVisible() Then
                CollectColumns(Item.GetChildObjects(), Columns, Request, Truncate, State);
            EndIf;
        EndIf;
    EndDo;
EndProcedure

Function ReadClientError(Application, Report, Status)
    CurrentError = Application.GetCurrentErrorInfo();
    If CurrentError = Undefined Then
        Return False;
    EndIf;
    Report.Insert("error", ОбработкаОшибок.ПодробноеПредставлениеОшибки(CurrentError));
    Report.status = Status;
    Return True;
EndFunction

Function NormalizeFormName(Name)
    Parts = StrSplit(Name, ".");
    If Parts.Count() = 2 Then
        If Parts[0] = "ОбщаяФорма" Then
            Parts[0] = "CommonForm";
        EndIf;
    ElsIf Parts.Count() = 3 Or Parts.Count() = 4 Then
        If Parts[0] = "ВнешняяОбработка" Then
            Parts[0] = "ExternalDataProcessor";
        ElsIf Parts[0] = "ВнешнийОтчет" Then
            Parts[0] = "ExternalReport";
        ElsIf Parts[0] = "Обработка" Then
            Parts[0] = "DataProcessor";
        ElsIf Parts[0] = "Отчет" Then
            Parts[0] = "Report";
        ElsIf Parts[0] = "Константа" Then
            Parts[0] = "Constant";
        ElsIf Parts[0] = "Документ" Then
            Parts[0] = "Document";
        ElsIf Parts[0] = "Справочник" Then
            Parts[0] = "Catalog";
        ElsIf Parts[0] = "ЖурналДокументов" Then
            Parts[0] = "DocumentJournal";
        ElsIf Parts[0] = "ПланВидовХарактеристик" Then
            Parts[0] = "ChartOfCharacteristicTypes";
        ElsIf Parts[0] = "ПланСчетов" Then
            Parts[0] = "ChartOfAccounts";
        ElsIf Parts[0] = "ПланВидовРасчета" Then
            Parts[0] = "ChartOfCalculationTypes";
        ElsIf Parts[0] = "ПланОбмена" Then
            Parts[0] = "ExchangePlan";
        ElsIf Parts[0] = "БизнесПроцесс" Then
            Parts[0] = "BusinessProcess";
        ElsIf Parts[0] = "Задача" Then
            Parts[0] = "Task";
        ElsIf Parts[0] = "РегистрСведений" Then
            Parts[0] = "InformationRegister";
        ElsIf Parts[0] = "РегистрНакопления" Then
            Parts[0] = "AccumulationRegister";
        ElsIf Parts[0] = "РегистрБухгалтерии" Then
            Parts[0] = "AccountingRegister";
        ElsIf Parts[0] = "РегистрРасчета" Then
            Parts[0] = "CalculationRegister";
        EndIf;
        If Parts[2] = "Форма" Then
            Parts[2] = "Form";
        ElsIf Parts[2] = "ФормаОбъекта" Then
            Parts[2] = "ObjectForm";
        ElsIf Parts[2] = "ФормаСписка" Then
            Parts[2] = "ListForm";
        ElsIf Parts[2] = "ФормаВыбора" Then
            Parts[2] = "ChoiceForm";
        ElsIf Parts[2] = "ФормаГруппы" Then
            Parts[2] = "FolderForm";
        ElsIf Parts[2] = "ФормаВыбораГруппы" Then
            Parts[2] = "FolderChoiceForm";
        ElsIf Parts[2] = "ФормаЗаписи" Then
            Parts[2] = "RecordForm";
        EndIf;
    EndIf;
    Return Lower(StrConcat(Parts, "."));
EndFunction

Function VisibleMessages(Window, Report, PresenceKey)
    Try
        Messages = Window.GetUserMessageTexts();
        Report.Insert(PresenceKey, True);
        Return Messages;
    Except
        Detail = ОбработкаОшибок.ПодробноеПредставлениеОшибки(ИнформацияОбОшибке());
        If StrFind(Detail, "Cannot call the method for this object") > 0
            Or StrFind(Detail, "The method cannot be called for this object type") > 0
            Or StrFind(Detail, "Метод не может быть вызван для данного объекта") > 0 Then
            Report.Insert(PresenceKey, False);
            Return New Array;
        EndIf;
        Raise;
    EndTry;
EndFunction

// A point in time the wrapper measures the parts of the check between; a step mark names the step, and
// the marks of named scenarios name the scenario by its number.
Procedure MarkTime(Report, Name, StepNumber = Undefined, Action = Undefined, ScenarioNumber = Undefined)
    Mark = New Structure("name,at", Name, CurrentUniversalDateInMilliseconds());
    If StepNumber <> Undefined Then
        Mark.Insert("step", StepNumber);
        Mark.Insert("action", Action);
    EndIf;
    If ScenarioNumber <> Undefined Then
        Mark.Insert("scenario", ScenarioNumber);
    EndIf;
    Report.timingMarks.Add(Mark);
EndProcedure

Procedure SaveReport(Report, Destination)
    Writer = New JSONWriter;
    Writer.SetString();
    WriteJSON(Writer, Report);
    Document = New TextDocument;
    Document.SetText(Writer.Close());
    Pending = Destination + ".tmp";
    Document.Write(Pending, TextEncoding.UTF8);
    MoveFile(Pending, Destination);
EndProcedure

#EndRegion

#EndIf
