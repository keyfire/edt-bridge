/*
 * edt-bridge - a 1C:EDT bridge that exposes the live EDT model over MCP.
 * Copyright 2026 edt-bridge contributors.
 *
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at
 *
 *     http://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing, software
 * distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 * See the License for the specific language governing permissions and
 * limitations under the License.
 */
package io.github.keyfire.edtbridge.edt;

import static org.junit.jupiter.api.Assertions.*;

import java.lang.reflect.Proxy;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import org.eclipse.emf.common.util.URI;
import org.eclipse.emf.ecore.EObject;
import org.eclipse.emf.ecore.InternalEObject;
import org.eclipse.xtext.naming.QualifiedName;
import org.eclipse.xtext.resource.EObjectDescription;
import org.eclipse.xtext.resource.IEObjectDescription;
import org.junit.jupiter.api.Test;
import com._1c.g5.v8.bm.core.IBmTransaction;
import com._1c.g5.v8.dt.form.model.Decoration;
import com._1c.g5.v8.dt.form.model.Form;
import com._1c.g5.v8.dt.form.model.FormCommand;
import com._1c.g5.v8.dt.form.model.FormFactory;
import com._1c.g5.v8.dt.form.model.FormField;
import com._1c.g5.v8.dt.form.model.FormPackage;
import com._1c.g5.v8.dt.form.model.InputFieldExtInfo;
import com._1c.g5.v8.dt.form.model.ManagedFormDecorationType;
import com._1c.g5.v8.dt.form.model.ManagedFormFieldType;
import com._1c.g5.v8.dt.form.model.PictureDecorationExtInfo;
import com._1c.g5.v8.dt.mcore.McoreFactory;
import com._1c.g5.v8.dt.mcore.Picture;
import com._1c.g5.v8.dt.mcore.PictureRef;
import com._1c.g5.v8.dt.metadata.common.ClientRunMode;
import com._1c.g5.v8.dt.metadata.mdclass.*;
import com._1c.g5.v8.dt.metadata.mdclass.extension.*;
import com._1c.g5.v8.dt.metadata.mdclass.extension.type.MdPropertyState;
import com._1c.g5.v8.dt.platform.IEObjectProvider;
import com._1c.g5.v8.dt.platform.model.PlatformFactory;
import com._1c.g5.v8.dt.platform.version.Version;

/**
 * SDK regression tests for extension module adoption across metadata types, extension root
 * settings in Configuration.mdo, and strict StdPicture validation/clearing.
 */
class ExtensionAdoptAndPicturesTest {
    private static final MdClassFactory MD = MdClassFactory.eINSTANCE;
    private static final MdClassExtensionFactory EXT = MdClassExtensionFactory.eINSTANCE;

    @Test
    void extendModuleSupportsHttpServiceWebServiceAndAllModuleBearingMetadataObjects() {
        HTTPService http = MD.createHTTPService();
        http.setExtension(EXT.createHTTPServiceExtension());
        assertEquals(List.of("Module"), AdoptedModuleExtension.moduleTypeNames(
                AdoptedModuleExtension.availableSlots(http.eClass())));
        AdoptedModuleExtension.apply(http, null);
        assertEquals(MdPropertyState.EXTENDED, ((HTTPServiceExtension) http.getExtension()).getModule());

        WebService ws = MD.createWebService();
        ws.setExtension(EXT.createWebServiceExtension());
        AdoptedModuleExtension.apply(ws, "Module");
        assertEquals(MdPropertyState.EXTENDED, ((WebServiceExtension) ws.getExtension()).getModule());

        CommonModule cm = MD.createCommonModule();
        cm.setExtension(EXT.createCommonModuleExtension());
        AdoptedModuleExtension.apply(cm, null);
        assertEquals(MdPropertyState.EXTENDED, ((CommonModuleExtension) cm.getExtension()).getModule());

        List<MdObject> dbObjects = List.of(
                withExt(MD.createCatalog(), EXT.createCatalogExtension()),
                withExt(MD.createDocument(), EXT.createDocumentExtension()),
                withExt(MD.createExchangePlan(), EXT.createExchangePlanExtension()),
                withExt(MD.createBusinessProcess(), EXT.createBusinessProcessExtension()),
                withExt(MD.createTask(), EXT.createTaskExtension()),
                withExt(MD.createChartOfCharacteristicTypes(), EXT.createChartOfCharacteristicTypesExtension()),
                withExt(MD.createChartOfAccounts(), EXT.createChartOfAccountsExtension()),
                withExt(MD.createChartOfCalculationTypes(), EXT.createChartOfCalculationTypesExtension()));
        for (MdObject obj : dbObjects) {
            assertEquals(List.of("ObjectModule", "ManagerModule"),
                    AdoptedModuleExtension.moduleTypeNames(AdoptedModuleExtension.availableSlots(obj.eClass())),
                    obj.eClass().getName());
            AdoptedModuleExtension.apply(obj, null);
            BasicDbObjectExtension ext = (BasicDbObjectExtension) obj.getExtension();
            assertEquals(MdPropertyState.EXTENDED, ext.getObjectModule(), obj.eClass().getName());
            assertNotEquals(MdPropertyState.EXTENDED, ext.getManagerModule(), obj.eClass().getName());
            AdoptedModuleExtension.apply(obj, "ManagerModule");
            assertEquals(MdPropertyState.EXTENDED, ext.getManagerModule(), obj.eClass().getName());
        }

        DataProcessor dp = withExt(MD.createDataProcessor(), EXT.createDataProcessorExtension());
        AdoptedModuleExtension.apply(dp, "all");
        assertEquals(MdPropertyState.EXTENDED, ((DataProcessorExtension) dp.getExtension()).getObjectModule());
        assertEquals(MdPropertyState.EXTENDED, ((DataProcessorExtension) dp.getExtension()).getManagerModule());

        Report report = withExt(MD.createReport(), EXT.createReportExtension());
        AdoptedModuleExtension.apply(report, null);
        assertEquals(MdPropertyState.EXTENDED, ((ReportExtension) report.getExtension()).getObjectModule());

        InformationRegister ir = withExt(MD.createInformationRegister(), EXT.createInformationRegisterExtension());
        assertEquals(List.of("RecordSetModule", "ManagerModule"),
                AdoptedModuleExtension.moduleTypeNames(AdoptedModuleExtension.availableSlots(ir.eClass())));
        AdoptedModuleExtension.apply(ir, null);
        assertEquals(MdPropertyState.EXTENDED, ((InformationRegisterExtension) ir.getExtension()).getRecordSetModule());
        AdoptedModuleExtension.apply(ir, "ManagerModule");
        assertEquals(MdPropertyState.EXTENDED, ((InformationRegisterExtension) ir.getExtension()).getManagerModule());

        AccumulationRegister ar = withExt(MD.createAccumulationRegister(), EXT.createAccumulationRegisterExtension());
        AdoptedModuleExtension.apply(ar, "all");
        assertEquals(MdPropertyState.EXTENDED, ((AccumulationRegisterExtension) ar.getExtension()).getRecordSetModule());
        assertEquals(MdPropertyState.EXTENDED, ((AccumulationRegisterExtension) ar.getExtension()).getManagerModule());

        Constant constant = withExt(MD.createConstant(), EXT.createConstantExtension());
        assertEquals(List.of("ValueManagerModule", "ManagerModule"),
                AdoptedModuleExtension.moduleTypeNames(AdoptedModuleExtension.availableSlots(constant.eClass())));
        AdoptedModuleExtension.apply(constant, null);
        assertEquals(MdPropertyState.EXTENDED, ((ConstantExtension) constant.getExtension()).getValueManagerModule());
        AdoptedModuleExtension.apply(constant, "ManagerModule");
        assertEquals(MdPropertyState.EXTENDED, ((ConstantExtension) constant.getExtension()).getManagerModule());

        // CommonCommand inherits BasicCommandExtension (no CommonCommandExtension class): BFS must find
        // BasicCommandExtension before MdObjectExtension.
        List<AdoptedModuleExtension.Slot> commandSlots = AdoptedModuleExtension.availableSlots(
                MdClassPackage.Literals.COMMON_COMMAND);
        assertEquals(List.of("CommandModule"), AdoptedModuleExtension.moduleTypeNames(commandSlots));
        assertEquals("commandModule", commandSlots.get(0).featureName());
        CommonCommand commonCommand = withExt(MD.createCommonCommand(), EXT.createBasicCommandExtension());
        AdoptedModuleExtension.apply(commonCommand, null);
        assertEquals(MdPropertyState.EXTENDED, ((BasicCommandExtension) commonCommand.getExtension()).getCommandModule());

        // Unknown moduleType is refused with the object's valid slots listed.
        var badSlot = assertThrows(IllegalArgumentException.class,
                () -> AdoptedModuleExtension.apply(http, "ObjectModule"));
        assertTrue(badSlot.getMessage().contains("Module"), badSlot.getMessage());

        // Object without an extension block is refused.
        assertThrows(IllegalArgumentException.class, () -> AdoptedModuleExtension.apply(MD.createHTTPService(), null));
    }

    @Test
    void languageIsResolvableInConfigurationAndRefusesExtendModule() {
        Configuration cfg = MD.createConfiguration();
        Language english = MD.createLanguage();
        english.setName("English");
        english.setLanguageCode("en");
        assertEquals("languages", MetadataWriteGateway.findConfigFeature(cfg, english.eClass()).getName());

        IBmTransaction tx = (IBmTransaction) Proxy.newProxyInstance(
                getClass().getClassLoader(), new Class<?>[] { IBmTransaction.class },
                (proxy, method, args) -> "getTopObjectByFqn".equals(method.getName())
                        && "Language.English".equals(args[0]) ? english : null);
        assertSame(english, MetadataWriteGateway.resolveAdoptTarget(tx, "Language.English"));
        assertTrue(AdoptedModuleExtension.availableSlots(english.eClass()).isEmpty());
        var error = assertThrows(IllegalArgumentException.class,
                () -> AdoptedModuleExtension.resolveSlots(english.eClass(), null));
        assertTrue(error.getMessage().contains("no extendable module"), error.getMessage());
    }

    @Test
    void extensionConfigurationPropertiesUpdateReadBackAndValidateAtomically() {
        Configuration root = MD.createConfiguration();
        ConfigurationExtension ext = EXT.createConfigurationExtension();
        root.setExtension(ext);
        Language ru = MD.createLanguage();
        ru.setName("Русский");
        ru.setLanguageCode("ru");
        root.getLanguages().add(ru);
        root.setDefaultLanguage(ru);
        root.setNamePrefix("Ext_");
        root.setConfigurationExtensionPurpose(ConfigurationExtensionPurpose.CUSTOMIZATION);

        root.setCompatibilityMode(CompatibilityMode.VERSION8_325);
        root.setConfigurationExtensionCompatibilityMode(CompatibilityMode.VERSION8_325);

        Map<String, String> patch = new LinkedHashMap<>();
        patch.put("compatibilityMode", "8.3.24");
        patch.put("configurationExtensionCompatibilityMode", "8.5.1");
        patch.put("interfaceCompatibilityMode", "TaxiEnableVersion8_5");
        patch.put("defaultRunMode", "ManagedApplication");
        patch.put("compatibilityModeExtension", "Checked");
        patch.put("interfaceCompatibilityModeExtension", "Checked");
        patch.put("mainSectionCommandInterfaceExtension", "Extended");
        patch.put("defaultRunModeExtension", "Checked");
        patch.put("purpose", "AddOn");

        // Dry-run does not mutate the model.
        var preview = ExtensionProjectSettings.update(root, patch, false);
        assertEquals("8.3.24", preview.get("compatibilityMode").after());
        assertEquals("8.5.1", preview.get("configurationExtensionCompatibilityMode").after());
        assertEquals("TaxiEnableVersion8_5", preview.get("interfaceCompatibilityMode").after());
        assertEquals("ManagedApplication", preview.get("defaultRunMode").after());
        assertEquals("Checked", preview.get("compatibilityModeExtension").after());
        assertEquals("Extended", preview.get("mainSectionCommandInterfaceExtension").after());
        assertEquals(CompatibilityMode.VERSION8_325, root.getCompatibilityMode());
        assertNotEquals(MdPropertyState.EXTENDED, ext.getMainSectionCommandInterface());

        // Invalid value leaves the entire patch unapplied.
        assertThrows(IllegalArgumentException.class, () -> ExtensionProjectSettings.update(root,
                Map.of("compatibilityMode", "8.3.24", "mainSectionCommandInterfaceExtension", "BogusState"), true));
        assertEquals(CompatibilityMode.VERSION8_325, root.getCompatibilityMode());

        // Apply persists every property and extension control state.
        var applied = ExtensionProjectSettings.update(root, patch, true);
        assertEquals(preview, applied);
        assertEquals(CompatibilityMode.VERSION8_324, root.getCompatibilityMode());
        assertEquals(CompatibilityMode.VERSION8_51, root.getConfigurationExtensionCompatibilityMode());
        assertEquals(InterfaceCompatibilityMode.TAXI_ENABLE_VERSION8_5, root.getInterfaceCompatibilityMode());
        assertEquals(ClientRunMode.MANAGED_APPLICATION, root.getDefaultRunMode());
        assertEquals(MdPropertyState.CHECKED, ext.getCompatibilityMode());
        assertEquals(MdPropertyState.CHECKED, ext.getInterfaceCompatibilityMode());
        assertEquals(MdPropertyState.EXTENDED, ext.getMainSectionCommandInterface());
        assertEquals(MdPropertyState.CHECKED, ext.getDefaultRunMode());

        // Details and reference report all updated values.
        Map<String, String> details = ExtensionProjectSettings.details(root);
        assertEquals("8.3.24", details.get("compatibilityMode"));
        assertEquals("8.5.1", details.get("configurationExtensionCompatibilityMode"));
        assertEquals("TaxiEnableVersion8_5", details.get("interfaceCompatibilityMode"));
        assertEquals("ManagedApplication", details.get("defaultRunMode"));
        assertEquals("Checked", details.get("compatibilityModeExtension"));
        assertEquals("Extended", details.get("mainSectionCommandInterfaceExtension"));

        List<Map<String, Object>> reference = ExtensionProjectSettings.reference(root);
        for (String expected : List.of("compatibilityMode", "configurationExtensionCompatibilityMode",
                "interfaceCompatibilityMode", "defaultRunMode", "compatibilityModeExtension",
                "interfaceCompatibilityModeExtension", "mainSectionCommandInterfaceExtension",
                "defaultRunModeExtension")) {
            assertTrue(reference.stream().anyMatch(e -> expected.equals(e.get("name"))), expected);
        }

        // DontUse unsets compatibilityMode (resets to platform default) and resets extension control states to None.
        ExtensionProjectSettings.update(root, Map.of(
                "compatibilityMode", "DontUse",
                "compatibilityModeExtension", "DontUse",
                "mainSectionCommandInterfaceExtension", "None"), true);
        assertFalse(root.eIsSet(MdClassPackage.Literals.CONFIGURATION__COMPATIBILITY_MODE));
        assertEquals(MdPropertyState.NONE, ext.getCompatibilityMode());
        assertEquals(MdPropertyState.NONE, ext.getMainSectionCommandInterface());

        // Extension control keys are refused when ConfigurationExtension is absent.
        Configuration withoutExt = MD.createConfiguration();
        assertThrows(IllegalArgumentException.class, () -> ExtensionProjectSettings.update(
                withoutExt, Map.of("compatibilityModeExtension", "Checked"), false));
    }

    @Test
    void stdPictureValidationAcceptsRealPicturesRejectsUnknownAndStdExtAndClearsCleanly() {
        Version version = new Version(8, 5, 1);
        IEObjectProvider provider = pictureProvider(
                stdPic("StdPicture", "Post", "Провести"),
                stdPic("StdPicture", "Refresh", "Обновить"),
                stdPic("StdExtPicture", "Undo", "Отменить"),
                stdPic("StdExtPicture", "CopyToClipboard", "Копировать"));

        Form form = FormFactory.eINSTANCE.createForm();
        FormCommand command = FormFactory.eINSTANCE.createFormCommand();
        command.setName("RunAction");

        FormCommandEdits.Pictures resolver = raw -> FormPictures.reference(null, raw, version, provider);

        // 1. Valid StdPicture succeeds and resolves cleanly.
        var setValid = new FormCommandEdits.Options(null, null, null, null, "StdPicture.Post");
        FormCommandEdits.validate(form, setValid, resolver);
        FormCommandEdits.apply(form, command, setValid, version, resolver);
        assertTrue(command.eIsSet(FormPackage.Literals.FORM_COMMAND__PICTURE));
        assertNotNull(command.getPicture());
        assertInstanceOf(PictureRef.class, command.getPicture());
        assertNotNull(((PictureRef) command.getPicture()).getPicture());
        assertEquals("StdPicture.Post", FormCommandEdits.readProperties(form, command).get("picture"));

        // Russian BSL spelling resolves to canonical English StdPicture.Refresh.
        var setRu = new FormCommandEdits.Options(null, null, null, null, "БиблиотекаКартинок.Обновить");
        FormCommandEdits.apply(form, command, setRu, version, resolver);
        assertEquals("StdPicture.Refresh", FormCommandEdits.readProperties(form, command).get("picture"));

        // 2. Nonexistent StdPicture.NoSuchIcon is refused before write.
        var missingErr = assertThrows(IllegalArgumentException.class, () -> FormCommandEdits.validate(
                form, new FormCommandEdits.Options(null, null, null, null, "StdPicture.NoSuchIcon"), resolver));
        assertTrue(missingErr.getMessage().contains("NoSuchIcon"), missingErr.getMessage());

        // 3. EDT-only StdExtPicture names (Undo, CopyToClipboard) must be rejected as StdPicture.*.
        var extOnlyErr = assertThrows(IllegalArgumentException.class, () -> FormCommandEdits.validate(
                form, new FormCommandEdits.Options(null, null, null, null, "StdPicture.Undo"), resolver));
        assertTrue(extOnlyErr.getMessage().contains("no standard picture Undo"), extOnlyErr.getMessage());
        assertFalse(extOnlyErr.getMessage().contains("CopyToClipboard"), extOnlyErr.getMessage());

        // 4. Clearing picture with empty string unsets the feature cleanly (no empty Picture left).
        var clear = new FormCommandEdits.Options(null, null, null, null, "");
        FormCommandEdits.validate(form, clear, resolver);
        FormCommandEdits.apply(form, command, clear, version, resolver);
        assertNull(command.getPicture());
        assertFalse(command.eIsSet(FormPackage.Literals.FORM_COMMAND__PICTURE));
        assertNull(FormCommandEdits.readProperties(form, command).get("picture"));

        // 5. Clearing picture on Decoration, InputField and Form also unsets the EMF feature cleanly.
        Decoration deco = FormFactory.eINSTANCE.createDecoration();
        deco.setType(ManagedFormDecorationType.PICTURE);
        PictureDecorationExtInfo decoInfo = FormFactory.eINSTANCE.createPictureDecorationExtInfo();
        deco.setExtInfo(decoInfo);
        PictureRef ref = FormPictures.reference(null, "StdPicture.Post", version, provider);
        FormItemEdits.applySettings(deco, Map.of("picture", ref), type -> { }, false);
        assertEquals("StdPicture.Post", FormItemEdits.readSettings(deco).get("picture"));
        FormItemEdits.applySettings(deco, Map.of("picture", ""), type -> { }, false);
        assertNull(decoInfo.getPicture());
        assertFalse(decoInfo.eIsSet(FormPackage.Literals.PICTURE_DECORATION_EXT_INFO__PICTURE));

        FormField input = FormFactory.eINSTANCE.createFormField();
        input.setType(ManagedFormFieldType.INPUT_FIELD);
        InputFieldExtInfo inputInfo = FormFactory.eINSTANCE.createInputFieldExtInfo();
        input.setExtInfo(inputInfo);
        FormItemEdits.applySettings(input, Map.of("picture", FormPictures.reference(null, "StdPicture.Refresh", version, provider)),
                type -> { }, false);
        assertEquals("StdPicture.Refresh", FormItemEdits.readSettings(input).get("picture"));
        FormItemEdits.applySettings(input, Map.of("picture", ""), type -> { }, false);
        assertNull(inputInfo.getPicture());
        assertFalse(inputInfo.eIsSet(FormPackage.Literals.INPUT_FIELD_EXT_INFO__PICTURE));

        FormSettings.apply(form, Map.of("createButtonsGroupPicture", "StdPicture.Post"), true,
                raw -> FormPictures.reference(null, raw, version, provider));
        assertNotNull(form.getCreateButtonsGroupPicture());
        FormSettings.apply(form, Map.of("createButtonsGroupPicture", ""), true,
                raw -> FormPictures.reference(null, raw, version, provider));
        assertNull(form.getCreateButtonsGroupPicture());
        assertFalse(form.eIsSet(FormPackage.Literals.FORM__CREATE_BUTTONS_GROUP_PICTURE));
    }

    private static <T extends MdObject> T withExt(T object, MdObjectExtension extension) {
        object.setExtension(extension);
        return object;
    }

    private record PicSpec(String prefix, String en, String ru) { }

    private static PicSpec stdPic(String prefix, String en, String ru) {
        return new PicSpec(prefix, en, ru);
    }

    private static IEObjectProvider pictureProvider(PicSpec... specs) {
        Map<String, Picture> proxies = new LinkedHashMap<>();
        List<IEObjectDescription> descriptions = new java.util.ArrayList<>();
        for (PicSpec spec : specs) {
            URI uri = URI.createURI("v8std://pictures#" + spec.prefix + "." + spec.en);
            Picture proxy = PlatformFactory.eINSTANCE.createPlatformPicture();
            ((InternalEObject) proxy).eSetProxyURI(uri);
            String enName = spec.prefix + "." + spec.en;
            String ruName = spec.prefix + "." + spec.ru;
            proxies.put(enName, proxy);
            proxies.put(ruName, proxy);
            descriptions.add(EObjectDescription.create(QualifiedName.create(spec.prefix, spec.en), proxy,
                    Map.of("script", "intnl")));
            descriptions.add(EObjectDescription.create(QualifiedName.create(spec.prefix, spec.ru), proxy,
                    Map.of("script", "ru")));
        }
        return (IEObjectProvider) Proxy.newProxyInstance(
                ExtensionAdoptAndPicturesTest.class.getClassLoader(),
                new Class<?>[] { IEObjectProvider.class },
                (p, method, args) -> switch (method.getName()) {
                    case "getEObjectDescriptions" -> descriptions;
                    case "createProxy" -> {
                        Picture hit = proxies.get(args[0]);
                        if (hit == null) throw new IllegalArgumentException("unknown proxy: " + args[0]);
                        yield hit;
                    }
                    default -> throw new UnsupportedOperationException(method.getName());
                });
    }
}
