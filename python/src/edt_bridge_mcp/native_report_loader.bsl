#If Server Or ThickClientManagedApplication Or WebClient Or ThinClient Then

#Region Variables

// The form this launcher opened last, closed by EdtBridgeReopen before it opens the form again.
&AtClient
Var OpenedForm;

// Current scenario index for external print forms (0 on initial open, incremented on EdtBridgeReopen).
&AtClient
Var PrintFormIndex;

#EndRegion

#Region FormEventHandlers

&AtServer
Procedure OnCreateAtServer(Cancel, StandardProcessing)
    Reader = New JSONReader;
    Reader.OpenFile("@REQUEST_PATH@");
    Request = ReadJSON(Reader);
    Reader.Close();

    Address = PutToTempStorage(New BinaryData(Request.file), UUID);
    TargetKind = Request.kind;
    PrintFormMode = Request.Property("printForm") Or Request.Property("printForms");
    If TargetKind = "ExternalDataProcessor" Then
        If PrintFormMode Then
            // Cloud deployments run external print forms in safe mode; verify the same mode here.
            ReportName = ExternalDataProcessors.Connect(Address, , True);
        Else
            // The client runs an .epf it opens itself in unsafe mode; the check needs the same.
            Protection = New UnsafeOperationProtectionDescription;
            Protection.UnsafeOperationWarnings = False;
            ReportName = ExternalDataProcessors.Connect(Address, , False, Protection);
        EndIf;
    Else
        ReportName = ExternalReports.Connect(Address, , True);
    EndIf;
    MainFormName = Request.formName;
EndProcedure

&AtClient
Procedure OnOpen(Cancel)
    PrintFormIndex = 0;
    OpenTarget();
EndProcedure

#EndRegion

#Region FormCommandsEventHandlers

// The test manager presses it between named scenarios: the next scenario starts on a new form.
&AtClient
Procedure EdtBridgeReopen(Command)
    If OpenedForm <> Undefined And OpenedForm.IsOpen() Then
        OpenedForm.Close();
    EndIf;
    If PrintFormMode Then
        PrintFormIndex = PrintFormIndex + 1;
    EndIf;
    OpenTarget();
EndProcedure

#EndRegion

#Region Private

&AtClient
Procedure OpenTarget()
    If PrintFormMode Then
        OpenPrintForm(PrintFormIndex);
        Return;
    EndIf;
    FormPath = TargetKind + "." + ReportName + ".Form";
    If Not IsBlankString(MainFormName) Then
        FormPath = FormPath + "." + MainFormName;
    EndIf;
    OpenedForm = OpenForm(FormPath, , , True);
EndProcedure

&AtClient
Procedure OpenPrintForm(Index)
    Prepared = PreparePrintFormAtServer(Index);
    PrintCollection = УправлениеПечатьюКлиент.НоваяКоллекцияПечатныхФорм(Prepared.Ids);
    For Each Item In Prepared.Forms Do
        FormDesc = УправлениеПечатьюКлиент.ОписаниеПечатнойФормы(PrintCollection, Item.Id);
        If FormDesc <> Undefined Then
            FormDesc.ТабличныйДокумент = GetFromTempStorage(Item.SpreadsheetAddress);
            If Not IsBlankString(Item.Synonym) Then
                FormDesc.СинонимМакета = Item.Synonym;
            EndIf;
            If Item.Copies > 0 Then
                FormDesc.Экземпляров = Item.Copies;
            EndIf;
            If Not IsBlankString(Item.TemplatePath) Then
                FormDesc.ПолныйПутьКМакету = Item.TemplatePath;
            EndIf;
            If Item.FileName <> Undefined Then
                FormDesc.ИмяФайлаПечатнойФормы = Item.FileName;
            EndIf;
        EndIf;
    EndDo;
    PrintParams = УправлениеПечатьюКлиент.ПараметрыПечати();
    PrintParams.ВладелецФормы = ThisObject;
    If Not IsBlankString(Prepared.FormTitle) Then
        PrintParams.Заголовок = Prepared.FormTitle;
    EndIf;
    УправлениеПечатьюКлиент.ПечатьДокументов(PrintCollection, Prepared.PrintObjects, PrintParams);
EndProcedure

&AtServer
Function PreparePrintFormAtServer(Index)
    Reader = New JSONReader;
    Reader.OpenFile("@REQUEST_PATH@");
    Request = ReadJSON(Reader);
    Reader.Close();

    Spec = Undefined;
    If Request.Property("printForms") And TypeOf(Request.printForms) = Type("Array") And Request.printForms.Count() > 0 Then
        EffectiveIndex = Index;
        If EffectiveIndex < 0 Then
            EffectiveIndex = 0;
        ElsIf EffectiveIndex >= Request.printForms.Count() Then
            EffectiveIndex = Request.printForms.Count() - 1;
        EndIf;
        Spec = Request.printForms[EffectiveIndex];
    ElsIf Request.Property("printForm") Then
        Spec = Request.printForm;
    EndIf;
    If TypeOf(Spec) <> Type("Structure") Then
        Spec = New Structure;
    EndIf;

    Processor = ExternalDataProcessors.Create(ReportName);
    Info = Processor.СведенияОВнешнейОбработке();
    CommandInfo = ResolvePrintCommand(Info, Spec);
    ObjectsArray = ResolvePrintObjects(Info, Spec);

    PrintFormsTable = BuildPrintFormsTable(CommandInfo.Id, CommandInfo.Representation);
    PrintObjects = New ValueList;
    OutputParams = New Structure(
        "ПараметрыОтправки, КодЯзыка, ЗаголовокФормы, ДоступнаПечатьПоКомплектно",
        New Structure("Получатель, Тема, Текст"),
        "",
        "",
        False
    );

    Processor.Печать(ObjectsArray, PrintFormsTable, PrintObjects, OutputParams);

    Forms = New Array;
    Ids = New Array;
    For Each Row In PrintFormsTable Do
        Doc = Row.ТабличныйДокумент;
        If TypeOf(Doc) <> Type("SpreadsheetDocument") Then
            Continue;
        EndIf;
        Id = TrimAll(String(Row.ИмяМакета));
        If IsBlankString(Id) Then
            Continue;
        EndIf;
        Ids.Add(Id);
        Copies = 1;
        If TypeOf(Row.Экземпляров) = Type("Number") And Row.Экземпляров > 0 Then
            Copies = Row.Экземпляров;
        EndIf;
        Item = New Structure;
        Item.Insert("Id", Id);
        Item.Insert("Synonym", TrimAll(String(Row.СинонимМакета)));
        Item.Insert("SpreadsheetAddress", PutToTempStorage(Doc, UUID));
        Item.Insert("Copies", Copies);
        Item.Insert("TemplatePath", TrimAll(String(Row.ПолныйПутьКМакету)));
        Item.Insert("FileName", Row.ИмяФайлаПечатнойФормы);
        Forms.Add(Item);
    EndDo;

    If Forms.Count() = 0 Then
        FallbackId = CommandInfo.FirstId;
        Ids.Add(FallbackId);
        Item = New Structure;
        Item.Insert("Id", FallbackId);
        Item.Insert("Synonym", CommandInfo.Representation);
        Item.Insert("SpreadsheetAddress", PutToTempStorage(New SpreadsheetDocument, UUID));
        Item.Insert("Copies", 1);
        Item.Insert("TemplatePath", "");
        Item.Insert("FileName", Undefined);
        Forms.Add(Item);
    EndIf;

    FormTitle = "";
    If OutputParams.Property("ЗаголовокФормы") And TypeOf(OutputParams.ЗаголовокФормы) = Type("String") Then
        FormTitle = TrimAll(OutputParams.ЗаголовокФормы);
    EndIf;

    Result = New Structure;
    Result.Insert("Ids", StrConcat(Ids, ","));
    Result.Insert("Forms", Forms);
    Result.Insert("PrintObjects", PrintObjects);
    Result.Insert("FormTitle", FormTitle);
    Return Result;
EndFunction

&AtServerNoContext
Function ResolvePrintCommand(Info, Spec)
    RequestedId = "";
    If Spec.Property("command") And TypeOf(Spec.command) = Type("String") Then
        RequestedId = TrimAll(Spec.command);
    EndIf;

    FoundId = RequestedId;
    FoundTitle = "";
    FirstFallbackId = "";
    FirstFallbackTitle = "";
    If TypeOf(Info) = Type("Structure") And Info.Property("Команды") And Info.Команды <> Undefined Then
        For Each Row In Info.Команды Do
            RowId = TrimAll(String(Row.Идентификатор));
            If IsBlankString(RowId) Then
                Continue;
            EndIf;
            RowTitle = TrimAll(String(Row.Представление));
            RowMod = "";
            Try
                RowMod = Upper(TrimAll(String(Row.Модификатор)));
            Except
            EndTry;
            If Not IsBlankString(RequestedId) Then
                If Upper(RowId) = Upper(RequestedId) Then
                    FoundId = RowId;
                    FoundTitle = RowTitle;
                    Break;
                EndIf;
            Else
                If IsBlankString(FirstFallbackId) Then
                    FirstFallbackId = RowId;
                    FirstFallbackTitle = RowTitle;
                EndIf;
                If RowMod = "ПЕЧАТЬMXL" Then
                    FoundId = RowId;
                    FoundTitle = RowTitle;
                    Break;
                EndIf;
            EndIf;
        EndDo;
    EndIf;

    If IsBlankString(FoundId) Then
        FoundId = FirstFallbackId;
        FoundTitle = FirstFallbackTitle;
    EndIf;
    If IsBlankString(FoundId) Then
        Raise "External print form declared no print command in СведенияОВнешнейОбработке().";
    EndIf;

    FirstId = FoundId;
    For Each Part In StrSplit(FoundId, ",", False) Do
        Trimmed = TrimAll(Part);
        If Not IsBlankString(Trimmed) Then
            FirstId = Trimmed;
            Break;
        EndIf;
    EndDo;

    If IsBlankString(FoundTitle) And TypeOf(Info) = Type("Structure") And Info.Property("Наименование") Then
        FoundTitle = TrimAll(String(Info.Наименование));
    EndIf;
    If IsBlankString(FoundTitle) Then
        FoundTitle = FirstId;
    EndIf;

    Return New Structure("Id, FirstId, Representation", FoundId, FirstId, FoundTitle);
EndFunction

&AtServerNoContext
Function BuildPrintFormsTable(CommandId, DefaultSynonym)
    Table = Undefined;
    Try
        Table = УправлениеПечатью.ПодготовитьКоллекциюПечатныхФорм(CommandId);
    Except
        Table = Undefined;
    EndTry;

    If TypeOf(Table) = Type("ValueTable") Then
        For Each Row In Table Do
            If Row.СинонимМакета = Undefined Or IsBlankString(String(Row.СинонимМакета)) Then
                Row.СинонимМакета = DefaultSynonym;
            EndIf;
            If Row.Экземпляров = Undefined Or Row.Экземпляров <= 0 Then
                Row.Экземпляров = 1;
            EndIf;
        EndDo;
        Return Table;
    EndIf;

    Table = New ValueTable;
    Table.Columns.Add("ИмяМакета");
    Table.Columns.Add("ИмяВРЕГ");
    Table.Columns.Add("СинонимМакета");
    Table.Columns.Add("ТабличныйДокумент");
    Table.Columns.Add("ОфисныеДокументы");
    Table.Columns.Add("ИмяФайлаПечатнойФормы");
    Table.Columns.Add("Экземпляров");
    Table.Columns.Add("ПолныйПутьКМакету");
    Table.Columns.Add("Картинка");
    Table.Columns.Add("ДоступенВыводНаДругихЯзыках");
    Table.Indexes.Add("ИмяВРЕГ");

    For Each Part In StrSplit(CommandId, ",", False) Do
        Trimmed = TrimAll(Part);
        If IsBlankString(Trimmed) Then
            Continue;
        EndIf;
        Row = Table.Add();
        Row.ИмяМакета = Trimmed;
        Row.ИмяВРЕГ = Upper(Trimmed);
        Row.СинонимМакета = DefaultSynonym;
        Row.Экземпляров = 1;
        Row.ПолныйПутьКМакету = "";
        Row.ДоступенВыводНаДругихЯзыках = False;
    EndDo;
    Return Table;
EndFunction

&AtServerNoContext
Function ResolvePrintObjects(Info, Spec)
    ObjectsArray = New Array;
    If Spec.Property("objects") And TypeOf(Spec.objects) = Type("Array") Then
        For Each Entry In Spec.objects Do
            Ref = ResolveObjectRef(Entry);
            If Ref <> Undefined Then
                ObjectsArray.Add(Ref);
            EndIf;
        EndDo;
        Return ObjectsArray;
    EndIf;

    If TypeOf(Info) = Type("Structure") And Info.Property("Назначение") And Info.Назначение <> Undefined Then
        For Each Target In Info.Назначение Do
            Ref = AutoPickFirstObject(String(Target));
            If Ref <> Undefined Then
                ObjectsArray.Add(Ref);
                Break;
            EndIf;
        EndDo;
    EndIf;
    Return ObjectsArray;
EndFunction

&AtServerNoContext
Function ResolveObjectRef(Entry)
    If TypeOf(Entry) <> Type("Structure") Then
        Return Undefined;
    EndIf;
    Kind = Entry.kind;
    ObjName = Entry.name;
    Manager = ObjectManagerByKind(Kind, ObjName);
    If Manager = Undefined Then
        Raise "Unsupported metadata object kind for printForm.objects: " + Kind + "." + ObjName;
    EndIf;

    PreferStd = Entry.Property("preferStd") And Entry.preferStd = True;
    PrimaryUuid = ?(PreferStd, Entry.uuidStd, Entry.uuidNav);
    SecondaryUuid = ?(PreferStd, Entry.uuidNav, Entry.uuidStd);

    PrimaryRef = Manager.GetRef(New UUID(PrimaryUuid));
    If RefExistsInTable(Kind + "." + ObjName, PrimaryRef) Then
        Return PrimaryRef;
    EndIf;
    If SecondaryUuid <> PrimaryUuid Then
        SecondaryRef = Manager.GetRef(New UUID(SecondaryUuid));
        If RefExistsInTable(Kind + "." + ObjName, SecondaryRef) Then
            Return SecondaryRef;
        EndIf;
    EndIf;
    Return PrimaryRef;
EndFunction

&AtServerNoContext
Function ObjectManagerByKind(Kind, ObjName)
    If Kind = "Document" Then
        Return Documents[ObjName];
    ElsIf Kind = "Catalog" Then
        Return Catalogs[ObjName];
    ElsIf Kind = "BusinessProcess" Then
        Return BusinessProcesses[ObjName];
    ElsIf Kind = "Task" Then
        Return Tasks[ObjName];
    ElsIf Kind = "ChartOfCharacteristicTypes" Then
        Return ChartsOfCharacteristicTypes[ObjName];
    ElsIf Kind = "ChartOfAccounts" Then
        Return ChartsOfAccounts[ObjName];
    ElsIf Kind = "ChartOfCalculationTypes" Then
        Return ChartsOfCalculationTypes[ObjName];
    ElsIf Kind = "ExchangePlan" Then
        Return ExchangePlans[ObjName];
    EndIf;
    Return Undefined;
EndFunction

&AtServerNoContext
Function RefExistsInTable(TableName, Ref)
    Query = New Query;
    Query.Text = "SELECT TOP 1 Ref FROM " + TableName + " WHERE Ref = &Ref";
    Query.SetParameter("Ref", Ref);
    Try
        Return Not Query.Execute().IsEmpty();
    Except
        Return False;
    EndTry;
EndFunction

&AtServerNoContext
Function AutoPickFirstObject(RawTarget)
    TableName = NormalizeTargetTableName(RawTarget);
    If IsBlankString(TableName) Then
        Return Undefined;
    EndIf;
    Query = New Query;
    Query.Text = "SELECT TOP 1 Ref FROM " + TableName + " WHERE NOT DeletionMark ORDER BY Ref";
    Try
        Selection = Query.Execute().Select();
        If Selection.Next() Then
            Return Selection.Ref;
        EndIf;
    Except
    EndTry;
    Query = New Query;
    Query.Text = "SELECT TOP 1 Ref FROM " + TableName + " ORDER BY Ref";
    Try
        Selection = Query.Execute().Select();
        If Selection.Next() Then
            Return Selection.Ref;
        EndIf;
    Except
    EndTry;
    Return Undefined;
EndFunction

&AtServerNoContext
Function NormalizeTargetTableName(RawTarget)
    Parts = StrSplit(TrimAll(RawTarget), ".", False);
    If Parts.Count() <> 2 Then
        Return "";
    EndIf;
    Kind = TrimAll(Parts[0]);
    Name = TrimAll(Parts[1]);
    If IsBlankString(Name) Then
        Return "";
    EndIf;
    If Kind = "Документ" Or Kind = "Document" Then
        Return "Document." + Name;
    ElsIf Kind = "Справочник" Or Kind = "Catalog" Then
        Return "Catalog." + Name;
    ElsIf Kind = "БизнесПроцесс" Or Kind = "BusinessProcess" Then
        Return "BusinessProcess." + Name;
    ElsIf Kind = "Задача" Or Kind = "Task" Then
        Return "Task." + Name;
    ElsIf Kind = "ПланВидовХарактеристик" Or Kind = "ChartOfCharacteristicTypes" Then
        Return "ChartOfCharacteristicTypes." + Name;
    ElsIf Kind = "ПланСчетов" Or Kind = "ChartOfAccounts" Then
        Return "ChartOfAccounts." + Name;
    ElsIf Kind = "ПланВидовРасчета" Or Kind = "ChartOfCalculationTypes" Then
        Return "ChartOfCalculationTypes." + Name;
    ElsIf Kind = "ПланОбмена" Or Kind = "ExchangePlan" Then
        Return "ExchangePlan." + Name;
    EndIf;
    Return "";
EndFunction

#EndRegion

#EndIf
