using System;
using System.Collections.Generic;
using System.Collections.Specialized;
using System.IO;
using System.Linq;
using System.Xml;
using System.Xml.Schema;

namespace BinaryAssetBuilder.Core.SageXml
{
    public class SchemaSet
    {
        private sealed class SchemaHashTable : SortedDictionary<XmlSchema, uint>
        {
        }

        private sealed class DependencyList
        {
            public string TypeName;
            public readonly List<uint> Children = new List<uint>();
            public List<DependencyList> FixedUpChildren;
            public Set<uint> GrandChildren;

            public DependencyList(string typeName)
            {
                TypeName = typeName;
            }
        }

        public const string XmlNamespace = "uri:ea.com:eala:asset";
        public const string XmlSchemaNamespace = "uri:ea.com:eala:asset:schema";

        private readonly Dictionary<XmlSchemaType, bool> _hashableTypes = new Dictionary<XmlSchemaType, bool>();
        private readonly SortedDictionary<string, DateTime> _schemaPaths = new SortedDictionary<string, DateTime>();
        private string _currentSchema = "<unknown>";
        private readonly SortedDictionary<string, StringCollection> _inheritanceMap = new SortedDictionary<string, StringCollection>();
        private SortedDictionary<uint, DependencyList> _dependencyTree = new SortedDictionary<uint, DependencyList>();
        private readonly Set<uint> _circularCheck = new Set<uint>();

        public XmlSchemaSet Schemas { get; } = new XmlSchemaSet();
        public XmlSchemaType XmlBaseAssetType { get; private set; }
        public XmlSchemaType XmlBaseInheritableAsset { get; private set; }
        public XmlSchemaType XmlAssetReferenceType { get; private set; }
        public XmlSchemaType XmlWeakReferenceType { get; private set; }
        public XmlSchemaType XmlFileReferenceType { get; private set; }
        public SortedDictionary<uint, int> AssetDependencies { get; private set; }

        public SchemaSet(bool countDependencies)
        {
            LoadSchemas(countDependencies);
        }

        // Resolve an absolute path whose on-disk casing may differ from `fullPath`, segment by segment, against the
        // real directory entries. Returns the real-cased path, or `fullPath` unchanged if no case-insensitive match
        // exists (so the caller's StreamReader still throws the original, legible not-found error). Each segment is
        // one directory listing only when the exact case is absent; terminates because the parent is strictly shorter.
        private static string ResolveCaseInsensitivePath(string fullPath)
        {
            if (File.Exists(fullPath) || Directory.Exists(fullPath))
            {
                return fullPath;
            }
            string parent = Path.GetDirectoryName(fullPath);
            if (string.IsNullOrEmpty(parent))
            {
                return fullPath;   // reached the root with no match
            }
            string resolvedParent = ResolveCaseInsensitivePath(parent);
            if (!Directory.Exists(resolvedParent))
            {
                return fullPath;   // a parent segment could not be resolved
            }
            string name = Path.GetFileName(fullPath);
            string exact = Path.Combine(resolvedParent, name);
            if (File.Exists(exact) || Directory.Exists(exact))
            {
                return exact;      // only the parent's casing was off
            }
            foreach (string entry in Directory.EnumerateFileSystemEntries(resolvedParent))
            {
                if (string.Equals(Path.GetFileName(entry), name, StringComparison.OrdinalIgnoreCase))
                {
                    return entry;
                }
            }
            return fullPath;       // no case-insensitive match for the final segment
        }

        private void ReadSchema(string baseDirectory, string schemaFile)
        {
            schemaFile = Path.IsPathRooted(schemaFile) ? Path.GetFullPath(schemaFile) : Path.GetFullPath(Path.Combine(baseDirectory, schemaFile));
            // EA's schema was authored on Windows (case-insensitive) and references some includes with casing that
            // does not match the on-disk tree -- e.g. CnC3Types.xsd includes "includes/Ref.xsd" while the directory
            // is "Includes/". On a case-sensitive filesystem (OpenWrath's native Linux) the exact-case path does not
            // exist, so a cold schema load fails. Resolve the path case-insensitively against the ACTUAL directory
            // entries, so the pristine bring-your-own schema loads without editing it (CLAUDE.md invariant 1). Scoped
            // to include/schema resolution; a no-op when the casing already matches (the common path -- one File.Exists).
            if (!File.Exists(schemaFile))
            {
                schemaFile = ResolveCaseInsensitivePath(schemaFile);
            }
            _currentSchema = schemaFile;
            string lower = schemaFile.ToLowerInvariant();
            if (_schemaPaths.ContainsKey(lower))
            {
                return;
            }
            // Use the real-cased path for filesystem ops (case-sensitive FS), and ALWAYS record
            // the dedup key. The original gated this on File.Exists(lower), but on a case-sensitive
            // filesystem the lowercased path doesn't exist, so the key was never added and includes
            // reached via different-case paths loaded repeatedly (duplicate type declarations).
            _schemaPaths.Add(lower, File.Exists(schemaFile) ? File.GetLastWriteTime(schemaFile) : System.DateTime.MinValue);
            string schema = null;
            using (StreamReader streamReader = new StreamReader(schemaFile))
            {
                schema = streamReader.ReadToEnd();
            }
            using StringReader stringReader = new(schema);
            XmlReader reader = XmlReader.Create(stringReader);
            XmlSchema xmlSchema = XmlSchema.Read(reader, null);
            foreach (XmlSchemaInclude include in xmlSchema.Includes.Cast<XmlSchemaInclude>())
            {
                ReadSchema(Path.GetDirectoryName(schemaFile), include.SchemaLocation);
            }
            xmlSchema.Includes.Clear();
            Schemas.Add(xmlSchema);
        }

        private void BuildGrandchildren(DependencyList list)
        {
            if (list.FixedUpChildren is not null)
            {
                return;
            }
            list.FixedUpChildren = new List<DependencyList>();
            list.GrandChildren = new Set<uint>();
            foreach (uint child in list.Children)
            {
                if (_dependencyTree.TryGetValue(child, out DependencyList value))
                {
                    list.FixedUpChildren.Add(value);
                }
                list.GrandChildren.Add(child);
            }
            foreach (DependencyList fixedUpChild in list.FixedUpChildren)
            {
                BuildGrandchildren(fixedUpChild);
                if (fixedUpChild != list)
                {
                    foreach (uint grandChild in fixedUpChild.GrandChildren)
                    {
                        list.GrandChildren.Add(grandChild);
                    }
                }
            }
        }

        private void CountReference(uint typeId, XmlAttribute[] unhandled)
        {
            foreach (XmlAttribute xmlAttribute in unhandled)
            {
                if (xmlAttribute.LocalName == "refType")
                {
                    _dependencyTree[typeId].Children.Add(InstanceHandle.GetTypeId(xmlAttribute.Value));
                    break;
                }
            }
        }

        private void BuildAssetDependencies(uint typeId, XmlSchemaSimpleType simple)
        {
            if (XmlSchemaType.IsDerivedFrom(simple, XmlAssetReferenceType, XmlSchemaDerivationMethod.None) && simple.UnhandledAttributes is not null)
            {
                CountReference(typeId, simple.UnhandledAttributes);
            }
        }

        private void BuildAssetDependencies(uint typeId, XmlSchemaAttribute simple)
        {
            bool isAssetReference = false;
            if (simple.AttributeSchemaType is not null)
            {
                BuildAssetDependencies(typeId, simple.AttributeSchemaType);
                isAssetReference = XmlSchemaType.IsDerivedFrom(simple.AttributeSchemaType, XmlAssetReferenceType, XmlSchemaDerivationMethod.None);
            }
            if (isAssetReference && simple.UnhandledAttributes is not null)
            {
                CountReference(typeId, simple.UnhandledAttributes);
            }
        }

        private void BuildAssetDependencies(uint typeId, XmlSchemaElement element)
        {
            bool isAssetReference = false;
            if (element.ElementSchemaType is not null)
            {
                BuildAssetDependencies(typeId, element.ElementSchemaType);
                isAssetReference = XmlSchemaType.IsDerivedFrom(element.ElementSchemaType, XmlAssetReferenceType, XmlSchemaDerivationMethod.None);
            }
            if (isAssetReference && element.UnhandledAttributes is not null)
            {
                CountReference(typeId, element.UnhandledAttributes);
            }
        }

        private void BuildAssetDependencies(uint typeId, XmlSchemaObjectCollection items)
        {
            foreach (XmlSchemaObject xmlSchemaObject in items)
            {
                if (xmlSchemaObject is XmlSchemaElement element)
                {
                    BuildAssetDependencies(typeId, element);
                }
                if (xmlSchemaObject is XmlSchemaAttribute simple)
                {
                    BuildAssetDependencies(typeId, simple);
                }
            }
        }

        private void BuildAssetDependencies(uint typeId, XmlSchemaParticle particle)
        {
            if (particle is XmlSchemaChoice xmlSchemaChoice)
            {
                BuildAssetDependencies(typeId, xmlSchemaChoice.Items);
            }
            if (particle is XmlSchemaSequence xmlSchemaSequence)
            {
                BuildAssetDependencies(typeId, xmlSchemaSequence.Items);
            }
            if (particle is XmlSchemaAll xmlSchemaAll)
            {
                BuildAssetDependencies(typeId, xmlSchemaAll.Items);
            }
            if (particle is XmlSchemaElement element)
            {
                BuildAssetDependencies(typeId, element);
            }
        }

        private void BuildAssetDependencies(uint typeId, XmlSchemaComplexContentExtension complex)
        {
            if (complex.Attributes is not null)
            {
                BuildAssetDependencies(typeId, complex.Attributes);
            }
            if (complex.Particle is not null)
            {
                BuildAssetDependencies(typeId, complex.Particle);
            }
        }

        private void BuildAssetDependencies(uint typeId, XmlSchemaSimpleContentExtension simple)
        {
            if (simple.Attributes is not null)
            {
                BuildAssetDependencies(typeId, simple.Attributes);
            }
        }

        private void BuildAssetDependencies(uint typeId, XmlSchemaContentModel contentModel)
        {
            if (contentModel.Content is XmlSchemaComplexContentExtension complex)
            {
                BuildAssetDependencies(typeId, complex);
            }
            if (contentModel.Content is XmlSchemaSimpleContentExtension simple)
            {
                BuildAssetDependencies(typeId, simple);
            }
        }

        private void BuildAssetDependencies(uint typeId, XmlSchemaComplexType complex)
        {
            if (complex.Attributes is not null)
            {
                BuildAssetDependencies(typeId, complex.Attributes);
            }
            if (complex.Particle is not null)
            {
                BuildAssetDependencies(typeId, complex.Particle);
            }
            if (complex.ContentModel is not null)
            {
                BuildAssetDependencies(typeId, complex.ContentModel);
            }
        }
        private void BuildAssetDependencies(uint typeId, XmlSchemaType type)
        {
            uint id = 0;
            if (type.Name is not null)
            {
                id = InstanceHandle.GetTypeId(type.Name);
                if (_circularCheck.Contains(id))
                {
                    return;
                }
                _circularCheck.Add(id);
            }
            if (type.BaseXmlSchemaType is not null)
            {
                BuildAssetDependencies(typeId, type.BaseXmlSchemaType);
            }
            if (type is XmlSchemaComplexType complex)
            {
                BuildAssetDependencies(typeId, complex);
            }
            else if (type is XmlSchemaSimpleType simple)
            {
                BuildAssetDependencies(typeId, simple);
            }
            else
            {
                if (id == 0u)
                {
                    return;
                }
                _circularCheck.Remove(id);
            }
        }

        private void SetupHashableTypes()
        {
            foreach (StringHashBinDescriptor hashBinDescriptor in Settings.Current.StringHashBinDescriptors)
            {
                _hashableTypes.Add(Schemas.GlobalTypes[new XmlQualifiedName(hashBinDescriptor.SchemaTypeName, XmlNamespace)] as XmlSchemaType, true);
            }
        }

        private void SetupHelperSchemaTypes()
        {
            XmlBaseAssetType = Schemas.GlobalTypes[new XmlQualifiedName("BaseAssetType", XmlNamespace)] as XmlSchemaType;
            XmlBaseInheritableAsset = Schemas.GlobalTypes[new XmlQualifiedName("BaseInheritableAsset", XmlNamespace)] as XmlSchemaType;
            XmlAssetReferenceType = Schemas.GlobalTypes[new XmlQualifiedName("AssetReference", XmlNamespace)] as XmlSchemaType;
            XmlWeakReferenceType = Schemas.GlobalTypes[new XmlQualifiedName("WeakReference", XmlNamespace)] as XmlSchemaType;
            XmlFileReferenceType = Schemas.GlobalTypes[new XmlQualifiedName("FileReference", XmlNamespace)] as XmlSchemaType;
            SetupHashableTypes();
        }

        private bool FlattenInheritanceTree(string typeName, SortedDictionary<string, StringCollection> dictionary)
        {
            if (_inheritanceMap.ContainsKey(typeName))
            {
                return true;
            }
            if (!dictionary.TryGetValue(typeName, out StringCollection collection))
            {
                return false;
            }
            StringCollection nCollection = new StringCollection();
            foreach (string index in collection)
            {
                nCollection.Add(index);
                bool flag = true;
                if (!_inheritanceMap.ContainsKey(index))
                {
                    flag = FlattenInheritanceTree(index, dictionary);
                }
                if (flag)
                {
                    foreach (string str in _inheritanceMap[index])
                    {
                        nCollection.Add(str);
                    }
                }
            }
            _inheritanceMap.Add(typeName, nCollection);
            return true;
        }

        // Prototype runtime-form binding for W3DAnimation (finding 0014). A shipped W3DAnimation is in its
        // compressed RUNTIME form: <W3DAnimation> ... <Channels> holding <Timecoded>/<Delta> channels. EA's
        // schema already defines those channel types (AnimationChannelTimecoded / AnimationChannelDelta, used by
        // the W3DAnimationRuntime type) but does not reach them from the authoring W3DAnimation's <Channels>
        // choice. We add that reach here, IN CODE, before Compile(), so the runtime channels become schema-bound
        // and the whole normal pipeline works through them (validation, reference-handling, instance hashing,
        // TypeId stamping, marshaling) while the asset element stays <W3DAnimation> (TypeHash unchanged). This
        // reuses EA's own types -- it invents nothing -- and never edits a bring-your-own schema file
        // (CLAUDE.md invariant 1). It is the PROTOTYPE binding; it is data-shaped so it migrates mechanically into
        // the schema-overlay registry once that exists (see ROADMAP). Guarded to the W3DAnimation type only, and
        // a no-op if the schema lacks it or has an unexpected shape (e.g. the RA3/TW schema variants).
        private static readonly (string Element, string Type)[] _runtimeAnimationChannelBindings =
        {
            ("Timecoded", "AnimationChannelTimecoded"),
            ("Delta",     "AnimationChannelDelta"),
        };

        private void BindRuntimeAnimationChannels() => AugmentRuntimeAnimationChannels(Schemas);

        // Core of the binding, exposed static so a BCL-only self-test (source/schema-selftest) can guard it with
        // NO game data: build a minimal schema, call this, Compile(), assert <Timecoded>/<Delta> bind under
        // W3DAnimation/Channels. The silent break of exactly this mechanism is what caused the finding-0014 detour,
        // so it gets a durable, CI-runnable guard.
        public static void AugmentRuntimeAnimationChannels(XmlSchemaSet schemas)
        {
            foreach (XmlSchema schema in schemas.Schemas())
            {
                foreach (XmlSchemaObject item in schema.Items)
                {
                    if (item is not XmlSchemaComplexType { Name: "W3DAnimation" } w3dAnimation)
                    {
                        continue;
                    }
                    XmlSchemaChoice channels = FindChannelsChoice(w3dAnimation);
                    if (channels is null)
                    {
                        return; // unexpected shape -> leave the schema exactly as EA shipped it
                    }
                    HashSet<string> present = new HashSet<string>(StringComparer.Ordinal);
                    foreach (XmlSchemaObject member in channels.Items)
                    {
                        if (member is XmlSchemaElement { Name: not null } existing)
                        {
                            present.Add(existing.Name);
                        }
                    }
                    bool changed = false;
                    foreach ((string element, string type) in _runtimeAnimationChannelBindings)
                    {
                        if (present.Contains(element))
                        {
                            continue; // idempotent: never add a channel the schema already reaches
                        }
                        channels.Items.Add(new XmlSchemaElement
                        {
                            Name = element,
                            SchemaTypeName = new XmlQualifiedName(type, XmlNamespace),
                        });
                        changed = true;
                    }
                    if (changed)
                    {
                        schemas.Reprocess(schema);
                    }
                    return;
                }
            }
        }

        // The xs:choice inside the authoring W3DAnimation's <Channels> element (ChannelScalar/ChannelQuaternion),
        // or null if the type is not shaped as expected. Walks the uncompiled model, so it must run before Compile().
        private static XmlSchemaChoice FindChannelsChoice(XmlSchemaComplexType w3dAnimation)
        {
            if ((w3dAnimation.ContentModel as XmlSchemaComplexContent)?.Content is not XmlSchemaComplexContentExtension extension)
            {
                return null;
            }
            if (extension.Particle is not XmlSchemaSequence sequence)
            {
                return null;
            }
            foreach (XmlSchemaObject member in sequence.Items)
            {
                if (member is XmlSchemaElement { Name: "Channels" } channels
                    && channels.SchemaType is XmlSchemaComplexType channelsType
                    && channelsType.Particle is XmlSchemaChoice choice)
                {
                    return choice;
                }
            }
            return null;
        }

        // Prototype runtime-form binding for W3DMesh — the mesh analogue of BindRuntimeAnimationChannels (above).
        // A shipped W3DMesh carries its vertex data in the PACKED (compile-time) form the game loads: an
        // interleaved vertex buffer + D3D vertex declaration + bone-remap table, produced by W3DMeshProcessor and
        // reached through the W3DMeshMarshalerHelper's typeless `VertexData` hook. EA's authoring schema only
        // declares the SOURCE tags (<Vertices>/<Normals>/...) the packer consumes; there is no element for the
        // packed output. The decompiler emits that packed block verbatim as a runtime <VertexData> element (the
        // packer is lossy, so decompress->re-pack can't reproduce the shipped bytes — same reason as the runtime
        // animation channels). We add, IN CODE before Compile(), an optional <VertexData> element at the front of
        // the W3DMesh content sequence and relax <Vertices> to optional, so BOTH forms validate: authoring (has
        // <Vertices>, no <VertexData>) and runtime (has <VertexData>, no <Vertices>). This never edits a
        // bring-your-own schema file (CLAUDE.md invariant 1); it is the PROTOTYPE binding and migrates into the
        // schema-overlay registry once that exists (ROADMAP). A no-op if the schema lacks W3DMesh or has an
        // unexpected shape (e.g. the RA3/TW variants), and idempotent (never adds a second <VertexData>).
        private void BindRuntimeMeshVertexData() => AugmentRuntimeMeshVertexData(Schemas);

        // Core of the mesh binding, exposed static so the BCL-only schema self-test can guard it with no game data.
        public static void AugmentRuntimeMeshVertexData(XmlSchemaSet schemas)
        {
            const string XsdNs = "http://www.w3.org/2001/XMLSchema";
            foreach (XmlSchema schema in schemas.Schemas())
            {
                foreach (XmlSchemaObject item in schema.Items)
                {
                    if (item is not XmlSchemaComplexType { Name: "W3DMesh" } w3dMesh)
                    {
                        continue;
                    }
                    XmlSchemaSequence sequence = FindMeshSequence(w3dMesh);
                    if (sequence is null)
                    {
                        return; // unexpected shape -> leave the schema exactly as EA shipped it
                    }
                    XmlSchemaElement vertices = null;
                    foreach (XmlSchemaObject member in sequence.Items)
                    {
                        if (member is XmlSchemaElement { Name: "VertexData" })
                        {
                            return; // idempotent: already bound
                        }
                        if (member is XmlSchemaElement { Name: "Vertices" } v)
                        {
                            vertices = v;
                        }
                    }

                    var stringName = new XmlQualifiedName("string", XsdNs);
                    var uintName = new XmlQualifiedName("unsignedInt", XsdNs);
                    var innerSeq = new XmlSchemaSequence();
                    foreach (string child in new[] { "VertexElementData", "VertexDeclaration", "Bones" })
                    {
                        innerSeq.Items.Add(new XmlSchemaElement { Name = child, MinOccurs = 0, SchemaTypeName = stringName });
                    }
                    var vertexDataType = new XmlSchemaComplexType { Particle = innerSeq };
                    vertexDataType.Attributes.Add(new XmlSchemaAttribute { Name = "NumVertices", SchemaTypeName = uintName });
                    vertexDataType.Attributes.Add(new XmlSchemaAttribute { Name = "VertexStride", SchemaTypeName = uintName });
                    var vertexData = new XmlSchemaElement { Name = "VertexData", MinOccurs = 0, SchemaType = vertexDataType };

                    sequence.Items.Insert(0, vertexData);
                    // Relax the authoring <Vertices> to optional so the runtime form (which omits it) validates.
                    if (vertices is not null)
                    {
                        vertices.MinOccurs = 0;
                    }

                    schemas.Reprocess(schema);
                    return;
                }
            }
        }

        // The xs:sequence inside the W3DMesh complexContent extension, or null if the type is not shaped as
        // expected. Walks the uncompiled model, so it must run before Compile().
        private static XmlSchemaSequence FindMeshSequence(XmlSchemaComplexType w3dMesh)
        {
            if ((w3dMesh.ContentModel as XmlSchemaComplexContent)?.Content is not XmlSchemaComplexContentExtension extension)
            {
                return null;
            }
            return extension.Particle as XmlSchemaSequence;
        }

        // Prototype runtime-form binding for the Texture record — the texture analogue of AugmentRuntimeMeshVertexData
        // (findings 0023/0024). A shipped Texture carries its pixels as a literal D3D9 DDS payload (the compile-time
        // output of EA's DXT compressor + mip generator, which is lossy and not bit-reproducible). EA's authoring
        // AssetTypeTexture.xsd declares only pipelineOnly directives (File/OutputFormat/GenerateMipMaps/...) — the
        // compile-time inputs to that packer — and an EMPTY content sequence; there is no element for the packed
        // output. The decompiler emits that payload verbatim as a runtime <Payload> base64 element (the packer is
        // lossy, so decode->re-encode can't reproduce the shipped bytes — same reason as the runtime mesh/animation
        // blocks). We add, IN CODE before Compile(), an optional <Payload> element to the Texture content sequence so
        // BOTH forms validate: authoring (no <Payload>) and runtime pass-through (has <Payload>). This never edits a
        // bring-your-own schema file (CLAUDE.md invariant 1); it is the PROTOTYPE binding and migrates into the
        // schema-overlay registry once that exists (ROADMAP). A no-op if the schema lacks Texture or has an
        // unexpected shape (e.g. the RA3/TW variants), and idempotent (never adds a second <Payload>).
        private void BindRuntimeTexturePayload() => AugmentRuntimeTexturePayload(Schemas);

        // Core of the texture binding, exposed static so the BCL-only schema self-test can guard it with no game data.
        public static void AugmentRuntimeTexturePayload(XmlSchemaSet schemas)
        {
            const string XsdNs = "http://www.w3.org/2001/XMLSchema";
            foreach (XmlSchema schema in schemas.Schemas())
            {
                foreach (XmlSchemaObject item in schema.Items)
                {
                    if (item is not XmlSchemaComplexType { Name: "Texture" } texture)
                    {
                        continue;
                    }
                    XmlSchemaSequence sequence = FindTextureSequence(texture);
                    if (sequence is null)
                    {
                        return; // unexpected shape -> leave the schema exactly as EA shipped it
                    }
                    foreach (XmlSchemaObject member in sequence.Items)
                    {
                        if (member is XmlSchemaElement { Name: "Payload" })
                        {
                            return; // idempotent: already bound
                        }
                    }
                    sequence.Items.Add(new XmlSchemaElement
                    {
                        Name = "Payload",
                        MinOccurs = 0,
                        SchemaTypeName = new XmlQualifiedName("string", XsdNs),
                    });
                    schemas.Reprocess(schema);
                    return;
                }
            }
        }

        // The xs:sequence inside the Texture complexContent extension, or null if the type is not shaped as
        // expected. Walks the uncompiled model, so it must run before Compile().
        private static XmlSchemaSequence FindTextureSequence(XmlSchemaComplexType texture)
        {
            if ((texture.ContentModel as XmlSchemaComplexContent)?.Content is not XmlSchemaComplexContentExtension extension)
            {
                return null;
            }
            return extension.Particle as XmlSchemaSequence;
        }

        // --- OpenWrath authoring-schema overlay ---------------------------------------------------------
        // EA's officially published KW Mod SDK schema omits a few AUTHORABLE elements its own engine (and
        // this compiler) support. Rather than edit a bring-your-own xsd file in place (CLAUDE.md invariant 1 —
        // the exact gap finding 0013 fell through), those completions live in OWNED, TRACKED overlay files
        // (schemas/kw/overlay/*.overlay.xml) and are applied here, IN CODE, before Compile().
        //
        // This is deliberately SEPARATE from the BindRuntime* augmenters above. Those bind RUNTIME FORMS —
        // synthetic elements (<VertexData>/<Payload>/runtime channels) with no authoring representation, used
        // only to pass lossy compiled bytes back through. The overlay is the opposite: ordinary AUTHORABLE
        // elements wiring EA's OWN already-defined types into a particle EA's published schema simply forgot to
        // reach. So it is file-driven, reviewable content, not a hardcoded runtime binding. No-op if the overlay
        // dir is absent (a BYO schema placed outside the standard layout) or a target type/particle shape isn't
        // found (a drifted or non-KW schema is left exactly as EA shipped it); idempotent per element.
        private void BindAuthoringSchemaOverlay()
        {
            string schemaPath = Settings.Current.SchemaPath;
            if (string.IsNullOrEmpty(schemaPath))
            {
                return;
            }
            schemaPath = Path.IsPathRooted(schemaPath)
                ? Path.GetFullPath(schemaPath)
                : Path.GetFullPath(Path.Combine(Directory.GetCurrentDirectory(), schemaPath));
            // The schema file sits at <schema-root>/xsd/CnC3Types.xsd; the overlay is its sibling <schema-root>/overlay.
            string overlayDir = Path.GetFullPath(Path.Combine(Path.GetDirectoryName(schemaPath), "..", "overlay"));
            ApplyAuthoringSchemaOverlay(Schemas, overlayDir);
        }

        // Read every *.overlay.xml in overlayDir (sorted, deterministic) and apply its entries. Exposed static
        // so the BCL-only schema self-test can guard it with no game data. Absent/empty dir -> no-op.
        public static void ApplyAuthoringSchemaOverlay(XmlSchemaSet schemas, string overlayDir)
        {
            if (string.IsNullOrEmpty(overlayDir) || !Directory.Exists(overlayDir))
            {
                return;
            }
            string[] files = Directory.GetFiles(overlayDir, "*.overlay.xml");
            Array.Sort(files, StringComparer.Ordinal);
            foreach (string file in files)
            {
                ApplyAuthoringSchemaOverlayFromXml(schemas, File.ReadAllText(file));
            }
        }

        // Apply one overlay document's <AddElement targetType=.. name=.. type=.. [minOccurs=..] [maxOccurs=..]/>
        // entries. Split out so the self-test exercises the parse+apply path from an in-memory string (matching
        // the other BCL-only guards).
        public static void ApplyAuthoringSchemaOverlayFromXml(XmlSchemaSet schemas, string overlayXml)
        {
            XmlDocument doc = new XmlDocument();
            doc.LoadXml(overlayXml);
            foreach (XmlNode node in doc.GetElementsByTagName("AddElement"))
            {
                if (node is not XmlElement add)
                {
                    continue;
                }
                string targetType = add.GetAttribute("targetType");
                string name = add.GetAttribute("name");
                string type = add.GetAttribute("type");
                if (string.IsNullOrEmpty(targetType) || string.IsNullOrEmpty(name) || string.IsNullOrEmpty(type))
                {
                    continue;
                }
                AddAuthoringElement(schemas, targetType, name, type,
                    add.GetAttribute("minOccurs"), add.GetAttribute("maxOccurs"));
            }
        }

        // Add one local xs:element (in the asset namespace) to the content particle of the named global
        // complexType. Idempotent (an element already present by name is left alone); no-op if the type or a
        // choice/sequence particle isn't found.
        private static void AddAuthoringElement(XmlSchemaSet schemas, string targetType, string name, string type,
                                                string minOccurs, string maxOccurs)
        {
            foreach (XmlSchema schema in schemas.Schemas())
            {
                foreach (XmlSchemaObject item in schema.Items)
                {
                    if (item is not XmlSchemaComplexType complexType || complexType.Name != targetType)
                    {
                        continue;
                    }
                    if (FindContentParticle(complexType) is not XmlSchemaGroupBase particle
                        || particle is not (XmlSchemaChoice or XmlSchemaSequence))
                    {
                        return; // unexpected shape -> leave the schema exactly as EA shipped it
                    }
                    foreach (XmlSchemaObject member in particle.Items)
                    {
                        if (member is XmlSchemaElement { Name: not null } existing && existing.Name == name)
                        {
                            return; // idempotent: element already reachable
                        }
                    }
                    XmlSchemaElement element = new XmlSchemaElement
                    {
                        Name = name,
                        SchemaTypeName = new XmlQualifiedName(type, XmlNamespace),
                    };
                    if (!string.IsNullOrEmpty(minOccurs))
                    {
                        element.MinOccursString = minOccurs;
                    }
                    if (!string.IsNullOrEmpty(maxOccurs))
                    {
                        element.MaxOccursString = maxOccurs;
                    }
                    particle.Items.Add(element);
                    schemas.Reprocess(schema);
                    return;
                }
            }
        }

        // The content particle (xs:choice/xs:sequence) of a complexType, declared directly or inside a
        // complexContent extension; null if neither. Walks the uncompiled model, so it must run before Compile().
        private static XmlSchemaGroupBase FindContentParticle(XmlSchemaComplexType complexType)
        {
            if ((complexType.ContentModel as XmlSchemaComplexContent)?.Content is XmlSchemaComplexContentExtension extension)
            {
                return extension.Particle as XmlSchemaGroupBase;
            }
            return complexType.Particle as XmlSchemaGroupBase;
        }

        private void LoadSchemas(bool countDependencies)
        {
            try
            {
                ReadSchema(Directory.GetCurrentDirectory(), Settings.Current.SchemaPath);
            }
            catch (Exception ex)
            {
                throw new BinaryAssetBuilderException(ex, ErrorCode.ReadingSchema, "Error encountered in schema '{0}'", _currentSchema);
            }
            BindRuntimeAnimationChannels();
            BindRuntimeMeshVertexData();
            BindRuntimeTexturePayload();
            BindAuthoringSchemaOverlay();
            Schemas.Compile();
            SetupHelperSchemaTypes();
            SortedDictionary<string, StringCollection> dictionary = new SortedDictionary<string, StringCollection>
            {
                { "BaseAssetType", new StringCollection() }
            };
            foreach (XmlSchemaType xmlSchemaType in Schemas.GlobalTypes.Values)
            {
                if (XmlSchemaType.IsDerivedFrom(xmlSchemaType, XmlBaseAssetType, XmlSchemaDerivationMethod.None))
                {
                    if (countDependencies)
                    {
                        uint typeId = InstanceHandle.GetTypeId(xmlSchemaType.Name);
                        _dependencyTree[typeId] = new DependencyList(xmlSchemaType.Name);
                        BuildAssetDependencies(typeId, xmlSchemaType);
                    }
                    if (xmlSchemaType.BaseXmlSchemaType is not null && !string.IsNullOrEmpty(xmlSchemaType.BaseXmlSchemaType.Name))
                    {
                        if (!dictionary.TryGetValue(xmlSchemaType.BaseXmlSchemaType.Name, out StringCollection collection))
                        {
                            collection = new StringCollection();
                            dictionary.Add(xmlSchemaType.BaseXmlSchemaType.Name, collection);
                        }
                        collection.Add(xmlSchemaType.Name);
                    }
                }
            }
            if (countDependencies)
            {
                AssetDependencies = new SortedDictionary<uint, int>();
                foreach (KeyValuePair<uint, DependencyList> dependencies in _dependencyTree)
                {
                    BuildGrandchildren(dependencies.Value);
                    AssetDependencies[dependencies.Key] = dependencies.Value.GrandChildren.Count;
                }
                _dependencyTree.Clear();
                _dependencyTree = null;
            }
            foreach (string key in dictionary.Keys)
            {
                FlattenInheritanceTree(key, dictionary);
            }
        }

        public bool IsHashableType(XmlSchemaType type)
        {
            return _hashableTypes.ContainsKey(type);
        }

        public XmlSchemaType GetXmlType(string typeName)
        {
            try
            {
                return Schemas.GlobalTypes[new XmlQualifiedName(typeName, XmlNamespace)] as XmlSchemaType;
            }
            catch
            {
                return null;
            }
        }

        public void ReloadIfchanged(bool countDependencies)
        {
            bool reload = false;
            if (countDependencies && AssetDependencies is null)
            {
                reload = true;
            }
            if (_schemaPaths is not null)
            {
                string lower = Settings.Current.SchemaPath.ToLowerInvariant();
                if (_schemaPaths.TryGetValue(lower, out DateTime dateTime))
                {
                    if (!File.Exists(lower) || File.GetLastWriteTime(lower) != dateTime)
                    {
                        reload = true;
                    }
                    else
                    {
                        foreach (KeyValuePair<string, DateTime> schemaPath in _schemaPaths)
                        {
                            if (!File.Exists(schemaPath.Key) || File.GetLastWriteTime(schemaPath.Key) != schemaPath.Value)
                            {
                                reload = true;
                                break;
                            }
                        }
                    }
                }
            }
            else
            {
                reload = true;
            }
            if (reload)
            {
                LoadSchemas(countDependencies);
            }
        }

        public StringCollection GetDerivedTypes(string typeName)
        {
            _inheritanceMap.TryGetValue(typeName, out StringCollection result);
            return result;
        }
    }
}
