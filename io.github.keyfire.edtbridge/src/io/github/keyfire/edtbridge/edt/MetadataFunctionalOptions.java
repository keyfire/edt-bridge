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

import java.util.ArrayList;
import java.util.Collection;
import java.util.IdentityHashMap;
import java.util.Iterator;
import java.util.List;
import java.util.Map;

import org.eclipse.emf.common.util.URI;
import org.eclipse.emf.ecore.EObject;

import com._1c.g5.v8.bm.core.IBmCrossReference;
import com._1c.g5.v8.bm.core.IBmObject;
import com._1c.g5.v8.bm.core.IBmTransaction;
import com._1c.g5.v8.dt.metadata.mdclass.Configuration;
import com._1c.g5.v8.dt.metadata.mdclass.Constant;
import com._1c.g5.v8.dt.metadata.mdclass.FunctionalOption;
import com._1c.g5.v8.dt.metadata.mdclass.FunctionalOptionsParameter;
import com._1c.g5.v8.dt.metadata.mdclass.InformationRegister;
import com._1c.g5.v8.dt.metadata.mdclass.MdClassPackage;
import com._1c.g5.v8.dt.metadata.mdclass.MdObject;

import io.github.keyfire.edtbridge.core.FunctionalOptionInfo;

/**
 * Resolves FunctionalOption bindings for a metadata object and its child members.
 *
 * <p>In a live BM model this queries the BM cross-reference index per target URI and only loads
 * FunctionalOption objects that actually reference the inspected object or its members, avoiding a
 * full-configuration scan. For detached EMF objects (such as SDK unit tests without a BM engine) it
 * falls back to the transaction's FunctionalOption iterator or owning Configuration.
 */
final class MetadataFunctionalOptions {

    private MetadataFunctionalOptions() { }

    static Lookup forTransaction(IBmTransaction transaction, MdObject root) {
        if (root == null || root instanceof Configuration || root instanceof FunctionalOption
                || root instanceof FunctionalOptionsParameter) {
            return Lookup.EMPTY;
        }
        return new Lookup(transaction, root);
    }

    static final class Lookup {
        static final Lookup EMPTY = new Lookup(null, null);

        private final IBmTransaction transaction;
        private final MdObject root;
        private final Map<FunctionalOption, FunctionalOptionInfo> described = new IdentityHashMap<>();
        private boolean detachedLoaded;
        private List<FunctionalOption> detachedOptions = List.of();
        private List<FunctionalOptionsParameter> detachedParameters = List.of();

        Lookup(IBmTransaction transaction, MdObject root) {
            this.transaction = transaction;
            this.root = root;
        }

        List<FunctionalOptionInfo> optionsFor(MdObject target) {
            if (root == null || target == null || target.eIsProxy()) {
                return List.of();
            }
            if (transaction != null && target instanceof IBmObject bm && bm.bmGetEngine() != null) {
                try {
                    URI uri = bm.bmGetUri();
                    if (uri == null) {
                        return List.of();
                    }
                    return optionsFromCrossReferences(transaction.getReferences(uri));
                } catch (RuntimeException ignored) {
                    return List.of();
                }
            }
            ensureDetachedIndex();
            if (detachedOptions.isEmpty()) {
                return List.of();
            }
            List<FunctionalOptionInfo> found = new ArrayList<>();
            for (FunctionalOption option : detachedOptions) {
                for (MdObject member : safeContent(option)) {
                    if (member != null && !member.eIsProxy() && MetadataObjectContent.sameMd(member, target)) {
                        FunctionalOptionInfo info = describeOption(option);
                        if (info != null) {
                            found.add(info);
                        }
                        break;
                    }
                }
            }
            return FunctionalOptionInfo.normalize(found);
        }

        List<FunctionalOptionInfo> optionsFromCrossReferences(Collection<IBmCrossReference> refs) {
            if (refs == null || refs.isEmpty()) {
                return List.of();
            }
            List<FunctionalOptionInfo> found = new ArrayList<>();
            for (IBmCrossReference xr : refs) {
                if (xr == null || !MdClassPackage.Literals.FUNCTIONAL_OPTION__CONTENT.equals(xr.getFeature())) {
                    continue;
                }
                IBmObject src;
                try {
                    src = xr.getObject();
                } catch (RuntimeException ignored) {
                    continue;
                }
                if (src instanceof FunctionalOption option && !option.eIsProxy()) {
                    FunctionalOptionInfo info = describeOption(option);
                    if (info != null) {
                        found.add(info);
                    }
                }
            }
            return FunctionalOptionInfo.normalize(found);
        }

        FunctionalOptionInfo describeOption(FunctionalOption option) {
            if (option == null || option.eIsProxy()) {
                return null;
            }
            if (described.containsKey(option)) {
                return described.get(option);
            }
            String name = option.getName();
            if (name == null || name.isBlank()) {
                described.put(option, null);
                return null;
            }
            MdObject location = safeLocation(option);
            String locationFqn = null;
            if (location != null && !location.eIsProxy()
                    && location.getName() != null && !location.getName().isBlank()) {
                locationFqn = MetadataObjectContent.fqnOf(location);
            }
            List<String> parameters = parametersForLocation(location);
            FunctionalOptionInfo info = new FunctionalOptionInfo(name, locationFqn, parameters);
            described.put(option, info);
            return info;
        }

        private List<String> parametersForLocation(MdObject location) {
            if (location == null || location.eIsProxy() || location instanceof Constant) {
                return List.of();
            }
            List<MdObject> targets = parameterTargets(location);
            if (targets.isEmpty()) {
                return List.of();
            }
            List<String> params = new ArrayList<>();
            for (MdObject paramTarget : targets) {
                if (transaction != null && paramTarget instanceof IBmObject pbm && pbm.bmGetEngine() != null) {
                    try {
                        URI uri = pbm.bmGetUri();
                        if (uri != null) {
                            params.addAll(parametersFromCrossReferences(transaction.getReferences(uri)));
                        }
                    } catch (RuntimeException ignored) {
                        // Missing parameter index must not break metadata reading.
                    }
                } else {
                    ensureDetachedIndex();
                    for (FunctionalOptionsParameter parameter : detachedParameters) {
                        if (parameter == null || parameter.eIsProxy()) {
                            continue;
                        }
                        for (MdObject used : safeUse(parameter)) {
                            if (used != null && !used.eIsProxy() && MetadataObjectContent.sameMd(used, paramTarget)) {
                                if (parameter.getName() != null && !parameter.getName().isBlank()) {
                                    params.add(parameter.getName());
                                }
                                break;
                            }
                        }
                    }
                }
            }
            return params;
        }

        static List<String> parametersFromCrossReferences(Collection<IBmCrossReference> refs) {
            if (refs == null || refs.isEmpty()) {
                return List.of();
            }
            List<String> params = new ArrayList<>();
            for (IBmCrossReference xr : refs) {
                if (xr == null || !MdClassPackage.Literals.FUNCTIONAL_OPTIONS_PARAMETER__USE.equals(xr.getFeature())) {
                    continue;
                }
                IBmObject src;
                try {
                    src = xr.getObject();
                } catch (RuntimeException ignored) {
                    continue;
                }
                if (src instanceof FunctionalOptionsParameter param && !param.eIsProxy()
                        && param.getName() != null && !param.getName().isBlank()) {
                    params.add(param.getName());
                }
            }
            return params;
        }

        private static List<MdObject> parameterTargets(MdObject location) {
            EObject owner = location.eContainer();
            if (owner instanceof InformationRegister reg) {
                List<MdObject> dims = new ArrayList<>();
                try {
                    for (MdObject dim : reg.getDimensions()) {
                        if (dim != null && !dim.eIsProxy()) {
                            dims.add(dim);
                        }
                    }
                } catch (RuntimeException ignored) {
                    return List.of();
                }
                return dims;
            }
            if (owner instanceof MdObject ownerMd && !ownerMd.eIsProxy() && !(ownerMd instanceof Configuration)) {
                return List.of(ownerMd);
            }
            return List.of();
        }

        private void ensureDetachedIndex() {
            if (detachedLoaded) {
                return;
            }
            detachedLoaded = true;
            List<FunctionalOption> options = new ArrayList<>();
            List<FunctionalOptionsParameter> params = new ArrayList<>();
            Map<EObject, Boolean> seenOptions = new IdentityHashMap<>();
            Map<EObject, Boolean> seenParams = new IdentityHashMap<>();
            if (transaction != null) {
                collectTopObjects(MdClassPackage.Literals.FUNCTIONAL_OPTION, FunctionalOption.class,
                        options, seenOptions);
                collectTopObjects(MdClassPackage.Literals.FUNCTIONAL_OPTIONS_PARAMETER,
                        FunctionalOptionsParameter.class, params, seenParams);
            }
            if (root != null && root.eContainer() instanceof Configuration cfg) {
                for (FunctionalOption fo : cfg.getFunctionalOptions()) {
                    if (fo != null && !fo.eIsProxy() && seenOptions.put(fo, Boolean.TRUE) == null) {
                        options.add(fo);
                    }
                }
                for (FunctionalOptionsParameter param : cfg.getFunctionalOptionsParameters()) {
                    if (param != null && !param.eIsProxy() && seenParams.put(param, Boolean.TRUE) == null) {
                        params.add(param);
                    }
                }
            }
            detachedOptions = options;
            detachedParameters = params;
        }

        private <T extends MdObject> void collectTopObjects(org.eclipse.emf.ecore.EClass eclass,
                Class<T> type, List<T> target, Map<EObject, Boolean> seen) {
            try {
                Iterator<IBmObject> it = transaction.getTopObjectIterator(eclass);
                if (it == null) {
                    return;
                }
                while (it.hasNext()) {
                    IBmObject obj = it.next();
                    if (type.isInstance(obj) && !obj.eIsProxy() && seen.put(obj, Boolean.TRUE) == null) {
                        target.add(type.cast(obj));
                    }
                }
            } catch (RuntimeException ignored) {
                // Minimal mock transactions may not implement getTopObjectIterator.
            }
        }

        private static MdObject safeLocation(FunctionalOption option) {
            try {
                return option.getLocation();
            } catch (RuntimeException ignored) {
                return null;
            }
        }

        private static List<MdObject> safeContent(FunctionalOption option) {
            try {
                List<MdObject> content = option.getContent();
                return content == null ? List.of() : content;
            } catch (RuntimeException ignored) {
                return List.of();
            }
        }

        private static List<MdObject> safeUse(FunctionalOptionsParameter parameter) {
            try {
                List<MdObject> use = parameter.getUse();
                return use == null ? List.of() : use;
            } catch (RuntimeException ignored) {
                return List.of();
            }
        }
    }
}
