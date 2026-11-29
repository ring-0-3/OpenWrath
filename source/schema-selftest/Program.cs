using System;
using System.Collections.Generic;
using System.IO;
using System.Xml;
using System.Xml.Schema;
using BinaryAssetBuilder.Core.SageXml;

namespace BinaryAssetBuilder.SchemaSelfTest
{
    // Durable, CI-runnable guard for SchemaSet.AugmentRuntimeAnimationChannels (finding 0014). The silent break
    // of exactly this mechanism — the runtime W3DAnimation channels not being schema-bound — is what caused the
    // whole detour and a "Critical: Element Timecoded ... doesn't have a schema type" at compile time. The
    // byte-exact round-trip would also catch it, but that needs game data and a full build; this catches a
    // regression with NO game data, in CI, using only a tiny synthetic schema and the BCL XSD validator.
    //
    // It asserts the OBSERVABLE invariant (not an implementation detail): after augmentation, <Timecoded>/<Delta>
    // are accepted under W3DAnimation/Channels; and a negative control proves the un-augmented schema rejects
    // them, so the test can never pass vacuously.
    public static class Program
    {
        private const string Ns = "uri:ea.com:eala:asset";

        // Minimal schema mirroring the shape the augmentation navigates: W3DAnimation (complexContent extension,
        // a <Channels> element with an inline complexType whose particle is a choice of the AUTHORING channels),
        // plus EA's runtime channel types that the augmentation binds to. Nothing here is EA content — it is a
        // hand-written structural stand-in.
        private const string SchemaXsd = @"<?xml version='1.0'?>
<xs:schema xmlns:xs='http://www.w3.org/2001/XMLSchema'
           targetNamespace='uri:ea.com:eala:asset'
           xmlns='uri:ea.com:eala:asset'
           elementFormDefault='qualified'>
  <xs:complexType name='BaseAssetType'/>
  <xs:complexType name='AnimationChannelBaseRuntime'>
    <xs:attribute name='Pivot' type='xs:unsignedShort'/>
  </xs:complexType>
  <xs:complexType name='AnimationChannelTimecoded'>
    <xs:complexContent><xs:extension base='AnimationChannelBaseRuntime'/></xs:complexContent>
  </xs:complexType>
  <xs:complexType name='AnimationChannelDelta'>
    <xs:complexContent><xs:extension base='AnimationChannelBaseRuntime'/></xs:complexContent>
  </xs:complexType>
  <xs:complexType name='AnimationChannelScalar'/>
  <xs:complexType name='AnimationChannelQuaternion'/>
  <xs:complexType name='W3DAnimation'>
    <xs:complexContent>
      <xs:extension base='BaseAssetType'>
        <xs:sequence>
          <xs:element name='Channels'>
            <xs:complexType>
              <xs:choice minOccurs='0' maxOccurs='unbounded'>
                <xs:element name='ChannelScalar' type='AnimationChannelScalar'/>
                <xs:element name='ChannelQuaternion' type='AnimationChannelQuaternion'/>
              </xs:choice>
            </xs:complexType>
          </xs:element>
        </xs:sequence>
      </xs:extension>
    </xs:complexContent>
  </xs:complexType>
  <xs:element name='W3DAnimation' type='W3DAnimation'/>
</xs:schema>";

        // A runtime-form animation: <Timecoded>/<Delta> channels, which the AUTHORING schema does not reach.
        private const string RuntimeInstance =
            "<W3DAnimation xmlns='uri:ea.com:eala:asset'><Channels>" +
            "<Timecoded Pivot='1'/><Delta Pivot='2'/>" +
            "</Channels></W3DAnimation>";

        // Minimal schema mirroring the shape AugmentRuntimeMeshVertexData navigates: W3DMesh (complexContent
        // extension) whose sequence has a REQUIRED authoring <Vertices> group and no element for the packed vertex
        // data. Nothing here is EA content — a hand-written structural stand-in.
        private const string MeshSchemaXsd = @"<?xml version='1.0'?>
<xs:schema xmlns:xs='http://www.w3.org/2001/XMLSchema'
           targetNamespace='uri:ea.com:eala:asset'
           xmlns='uri:ea.com:eala:asset'
           elementFormDefault='qualified'>
  <xs:complexType name='BaseRenderAssetType'/>
  <xs:complexType name='W3DMesh'>
    <xs:complexContent>
      <xs:extension base='BaseRenderAssetType'>
        <xs:sequence>
          <xs:element name='Vertices'>
            <xs:complexType>
              <xs:sequence><xs:element name='V' type='xs:string' maxOccurs='unbounded'/></xs:sequence>
            </xs:complexType>
          </xs:element>
        </xs:sequence>
      </xs:extension>
    </xs:complexContent>
  </xs:complexType>
  <xs:element name='W3DMesh' type='W3DMesh'/>
</xs:schema>";

        // A runtime-form mesh: a packed <VertexData> and NO authoring <Vertices>, which the authoring schema
        // neither declares (VertexData) nor permits (Vertices is required).
        private const string RuntimeMeshInstance =
            "<W3DMesh xmlns='uri:ea.com:eala:asset'>" +
            "<VertexData NumVertices='4' VertexStride='32'>" +
            "<VertexElementData>AAAA</VertexElementData><VertexDeclaration>AAAA</VertexDeclaration><Bones></Bones>" +
            "</VertexData></W3DMesh>";

        // Minimal schema mirroring the shape AugmentRuntimeTexturePayload navigates: Texture (complexContent
        // extension) whose content sequence is EMPTY and whose fields are pipelineOnly directives (here just a File
        // attribute), with no element for the packed DDS payload. Nothing here is EA content — a hand-written
        // structural stand-in.
        private const string TextureSchemaXsd = @"<?xml version='1.0'?>
<xs:schema xmlns:xs='http://www.w3.org/2001/XMLSchema'
           targetNamespace='uri:ea.com:eala:asset'
           xmlns='uri:ea.com:eala:asset'
           elementFormDefault='qualified'>
  <xs:complexType name='BaseAssetType'/>
  <xs:complexType name='Texture'>
    <xs:complexContent>
      <xs:extension base='BaseAssetType'>
        <xs:sequence/>
        <xs:attribute name='File' type='xs:string'/>
      </xs:extension>
    </xs:complexContent>
  </xs:complexType>
  <xs:element name='Texture' type='Texture'/>
</xs:schema>";

        // A runtime-form texture: a pass-through <Payload> (base64 DDS) and no authoring attributes, which the
        // authoring schema's empty sequence does not permit.
        private const string RuntimeTextureInstance =
            "<Texture xmlns='uri:ea.com:eala:asset'><Payload>AAAA</Payload></Texture>";

        // Minimal schema mirroring the two shapes SchemaSet.ApplyAuthoringSchemaOverlay navigates: a complexType
        // whose particle is a DIRECT xs:choice (like BehaviorModules) and a complexType whose content is an
        // xs:sequence inside a complexContent EXTENSION (like HordeGarrisonContainModuleData). The overlay adds one
        // authorable element to each. Nothing here is EA content — a hand-written structural stand-in.
        private const string OverlaySchemaXsd = @"<?xml version='1.0'?>
<xs:schema xmlns:xs='http://www.w3.org/2001/XMLSchema'
           targetNamespace='uri:ea.com:eala:asset'
           xmlns='uri:ea.com:eala:asset'
           elementFormDefault='qualified'>
  <xs:complexType name='ShareExperienceBehaviorModuleData'/>
  <xs:complexType name='Coord3D'><xs:attribute name='x' type='xs:string'/></xs:complexType>
  <xs:complexType name='GarrisonContainModuleData'/>
  <xs:complexType name='BehaviorModules'>
    <xs:choice minOccurs='0' maxOccurs='unbounded'>
      <xs:element name='ExistingModule' type='ShareExperienceBehaviorModuleData'/>
    </xs:choice>
  </xs:complexType>
  <xs:complexType name='HordeGarrisonContainModuleData'>
    <xs:complexContent>
      <xs:extension base='GarrisonContainModuleData'>
        <xs:sequence>
          <xs:element name='EntryOffset' type='Coord3D' minOccurs='0' maxOccurs='1'/>
        </xs:sequence>
      </xs:extension>
    </xs:complexContent>
  </xs:complexType>
  <xs:element name='BehaviorModules' type='BehaviorModules'/>
  <xs:element name='HordeGarrisonContainModuleData' type='HordeGarrisonContainModuleData'/>
</xs:schema>";

        // The owned overlay's two deltas, verbatim in the on-disk format (schemas/kw/overlay/*.overlay.xml).
        private const string OverlayXml =
            "<SchemaOverlay>" +
            "<AddElement targetType='BehaviorModules' name='ShareExperience' type='ShareExperienceBehaviorModuleData'/>" +
            "<AddElement targetType='HordeGarrisonContainModuleData' name='ExitPosition' type='Coord3D' minOccurs='0' maxOccurs='1'/>" +
            "</SchemaOverlay>";

        // Authoring instances using the two completed elements: EA's published schema does not reach either, so
        // both MUST be rejected without the overlay and accepted with it.
        private const string ShareExperienceInstance =
            "<BehaviorModules xmlns='uri:ea.com:eala:asset'><ShareExperience/></BehaviorModules>";
        private const string ExitPositionInstance =
            "<HordeGarrisonContainModuleData xmlns='uri:ea.com:eala:asset'><EntryOffset/><ExitPosition/></HordeGarrisonContainModuleData>";

        public static int Main(string[] args)
        {
            try
            {
                // Opt-in REAL-data mode (schema-overlay-gate.sh uses it): load the REAL bring-your-own schema through
                // the PRODUCTION SchemaSet (ReadSchema + the overlay bind + Compile) and assert the overlay makes the
                // two authoring completions reachable on EA's actual pristine schema. No args => synthetic CI mode.
                if (args.Length >= 2 && args[0] == "--real")
                {
                    return TestRealSchemaOverlay(args[1]);
                }
                int rc = TestAnimation();
                if (rc != 0)
                {
                    return rc;
                }
                rc = TestMesh();
                if (rc != 0)
                {
                    return rc;
                }
                rc = TestTexture();
                if (rc != 0)
                {
                    return rc;
                }
                rc = TestAuthoringOverlay();
                if (rc != 0)
                {
                    return rc;
                }
                return TestIncludeCaseResolution();
            }
            catch (Exception ex)
            {
                return Fail("unexpected error: " + ex);
            }
        }

        // REAL pristine-schema + overlay reachability, via the production SchemaSet load path (findings: the
        // authoring overlay must restore the exact reachability the pre-remediation in-place BYO edits provided).
        // Loads the real schema with the overlay (its sibling schemas/kw/overlay/ applied at schema-load), then
        // asserts BehaviorModules reaches <ShareExperience> and HordeGarrisonContainModuleData reaches <ExitPosition>.
        // Non-vacuity: the on-disk BYO xsd files are PRISTINE EA (those elements are absent), so reachability can
        // only come from the overlay (asserted below).
        private static int TestRealSchemaOverlay(string schemaPath)
        {
            if (!System.IO.File.Exists(schemaPath))
            {
                return Fail("real schema not found: " + schemaPath);
            }
            string gameObjectXsd = System.IO.Path.Combine(System.IO.Path.GetDirectoryName(schemaPath), "AssetTypeGameObject.xsd");
            if (System.IO.File.Exists(gameObjectXsd) && System.IO.File.ReadAllText(gameObjectXsd).Contains("ShareExperience"))
            {
                return Fail("non-vacuity check failed: the BYO AssetTypeGameObject.xsd already contains "
                            + "'ShareExperience' — it is NOT pristine EA, so this can't prove the overlay did it.");
            }
            BinaryAssetBuilder.Settings.Current = new BinaryAssetBuilder.Settings
            {
                SchemaPath = schemaPath,
                StringHashBinDescriptors = System.Array.Empty<BinaryAssetBuilder.StringHashBinDescriptor>(),
            };
            // Cold load through the production SchemaSet (ReadSchema resolves case-mismatched includes against the
            // real directory entries, so EA's 'includes/Ref.xsd' vs 'Includes/' loads cleanly on a case-sensitive FS).
            var schemaSet = new SchemaSet(false);   // production load: ReadSchema + overlay bind + Compile
            bool share = ReachesType(schemaSet, "BehaviorModules", "ShareExperience");
            bool exit = ReachesType(schemaSet, "HordeGarrisonContainModuleData", "ExitPosition");
            if (!share)
            {
                return Fail("real schema + overlay does NOT reach <ShareExperience> under BehaviorModules.");
            }
            if (!exit)
            {
                return Fail("real schema + overlay does NOT reach <ExitPosition> under HordeGarrisonContainModuleData.");
            }
            Console.WriteLine("schema-selftest: PASS (real) — pristine EA schema + overlay reaches <ShareExperience> "
                              + "and <ExitPosition> (BYO xsd files are pristine, so the overlay supplies them).");
            return 0;
        }

        private static bool ReachesType(SchemaSet set, string typeName, string elementName)
        {
            if (set.Schemas.GlobalTypes[new XmlQualifiedName(typeName, Ns)] is not XmlSchemaComplexType t)
            {
                return false;
            }
            return ReachesParticle(t.ContentTypeParticle, elementName);
        }

        private static bool ReachesParticle(XmlSchemaParticle particle, string name)
        {
            if (particle is XmlSchemaElement el)
            {
                return el.QualifiedName.Name == name;
            }
            if (particle is XmlSchemaGroupBase group)
            {
                foreach (XmlSchemaObject member in group.Items)
                {
                    if (member is XmlSchemaParticle p && ReachesParticle(p, name))
                    {
                        return true;
                    }
                }
            }
            return false;
        }

        private static int TestAnimation()
        {
            // Negative control: without augmentation the runtime channels MUST be rejected (else the test is
            // vacuous and would never notice a broken augmentation).
            List<string> before = Validate(LoadAnimation(augment: false), RuntimeInstance);
            if (before.Count == 0)
            {
                return Fail("negative control failed: the un-augmented schema accepted <Timecoded>/<Delta> — " +
                            "the test is vacuous (check the synthetic schema still models only ChannelScalar/Quaternion).");
            }

            // Positive: with augmentation the same instance MUST validate clean (the channels are now bound).
            List<string> after = Validate(LoadAnimation(augment: true), RuntimeInstance);
            if (after.Count != 0)
            {
                return Fail("augmentation did not bind the runtime channels — <Timecoded>/<Delta> still rejected " +
                            "under W3DAnimation/Channels:\n    " + string.Join("\n    ", after));
            }

            Console.WriteLine("schema-selftest: PASS — runtime W3DAnimation channels bind after augmentation " +
                              "(and are rejected without it).");
            return 0;
        }

        private static int TestMesh()
        {
            // NOTE (same caveat as TestAnimation): this guards the augmentation LOGIC against a synthetic schema
            // shape, not the real KW schema. Both augmenters no-op when the live schema doesn't match the expected
            // shape, so if EA's W3DMesh shape ever drifted this test would stay green while the real binding
            // silently stopped firing — only the byte-exact round-trip (needs game data) catches that.
            // Negative control: without augmentation the packed <VertexData> form MUST be rejected.
            List<string> before = Validate(LoadMesh(augment: false), RuntimeMeshInstance);
            if (before.Count == 0)
            {
                return Fail("negative control failed: the un-augmented mesh schema accepted the packed <VertexData> " +
                            "form — the test is vacuous (check <Vertices> is still required and <VertexData> undeclared).");
            }

            // Positive: with augmentation the runtime mesh MUST validate clean.
            List<string> after = Validate(LoadMesh(augment: true), RuntimeMeshInstance);
            if (after.Count != 0)
            {
                return Fail("augmentation did not bind the runtime vertex data — the packed <VertexData> form is still " +
                            "rejected under W3DMesh:\n    " + string.Join("\n    ", after));
            }

            Console.WriteLine("schema-selftest: PASS — runtime W3DMesh <VertexData> binds after augmentation " +
                              "(and is rejected without it).");
            return 0;
        }

        private static int TestTexture()
        {
            // NOTE (same caveat as TestMesh): guards the augmentation LOGIC against a synthetic schema shape, not the
            // real KW schema; the augmenter no-ops when the live schema doesn't match, so a shape drift would keep
            // this green while the real binding silently stopped firing — only the byte-exact round-trip catches that.
            // Negative control: without augmentation the pass-through <Payload> MUST be rejected (empty sequence).
            List<string> before = Validate(LoadTexture(augment: false), RuntimeTextureInstance);
            if (before.Count == 0)
            {
                return Fail("negative control failed: the un-augmented texture schema accepted the pass-through " +
                            "<Payload> form — the test is vacuous (check the Texture content sequence is still empty).");
            }

            // Positive: with augmentation the runtime texture MUST validate clean.
            List<string> after = Validate(LoadTexture(augment: true), RuntimeTextureInstance);
            if (after.Count != 0)
            {
                return Fail("augmentation did not bind the runtime texture payload — the pass-through <Payload> form " +
                            "is still rejected under Texture:\n    " + string.Join("\n    ", after));
            }

            Console.WriteLine("schema-selftest: PASS — runtime Texture <Payload> binds after augmentation " +
                              "(and is rejected without it).");
            return 0;
        }

        private static int TestAuthoringOverlay()
        {
            // The authoring overlay (schemas/kw/overlay/*.overlay.xml) carries the authorable elements EA's
            // PUBLISHED SDK schema omits (ShareExperience, HordeGarrison ExitPosition). It is applied on top of the
            // PRISTINE bring-your-own schema at schema-load, so the BYO xsd files are never edited in place
            // (CLAUDE.md invariant 1 / finding 0013). Unlike the runtime-form augmenters above, these are ordinary
            // authorable elements — this guards the overlay's parse+apply LOGIC with no game data. (Same caveat as
            // TestMesh/TestTexture: a synthetic schema shape, not the real KW schema; AddAuthoringElement no-ops on
            // an unexpected shape, so a real-schema drift would keep this green while the real binding stopped firing
            // — tools/schema-overlay-gate.sh checks the real pristine-schema+overlay resolution when data is present.)

            // Negative control: without the overlay, BOTH completed elements MUST be rejected (else the test is
            // vacuous). Covers a DIRECT choice particle (ShareExperience) and an extension-sequence (ExitPosition).
            List<string> shareBefore = Validate(LoadOverlay(apply: false), ShareExperienceInstance);
            List<string> exitBefore = Validate(LoadOverlay(apply: false), ExitPositionInstance);
            if (shareBefore.Count == 0 || exitBefore.Count == 0)
            {
                return Fail("negative control failed: the un-overlaid schema accepted <ShareExperience> and/or " +
                            "<ExitPosition> — the test is vacuous (check the synthetic schema omits both).");
            }

            // Positive: with the overlay applied the same instances MUST validate clean.
            List<string> shareAfter = Validate(LoadOverlay(apply: true), ShareExperienceInstance);
            if (shareAfter.Count != 0)
            {
                return Fail("overlay did not add <ShareExperience> to the BehaviorModules choice:\n    " +
                            string.Join("\n    ", shareAfter));
            }
            List<string> exitAfter = Validate(LoadOverlay(apply: true), ExitPositionInstance);
            if (exitAfter.Count != 0)
            {
                return Fail("overlay did not add <ExitPosition> to the HordeGarrisonContainModuleData sequence:\n    " +
                            string.Join("\n    ", exitAfter));
            }

            // Idempotence: applying the overlay twice must not break the schema (no duplicate element declaration).
            XmlSchemaSet twice = LoadSet(OverlaySchemaXsd);
            SchemaSet.ApplyAuthoringSchemaOverlayFromXml(twice, OverlayXml);
            SchemaSet.ApplyAuthoringSchemaOverlayFromXml(twice, OverlayXml);
            twice.Compile();
            if (Validate(twice, ShareExperienceInstance).Count != 0)
            {
                return Fail("overlay is not idempotent — applying it twice broke <ShareExperience> validation.");
            }

            // No-op on a missing overlay directory: the dir-based entry point must not throw (a BYO schema placed
            // outside the standard layout simply gets no overlay).
            XmlSchemaSet noDir = LoadSet(OverlaySchemaXsd);
            SchemaSet.ApplyAuthoringSchemaOverlay(noDir, Path.Combine(Path.GetTempPath(), "openwrath-no-such-overlay-dir"));
            noDir.Compile();
            if (Validate(noDir, ShareExperienceInstance).Count == 0)
            {
                return Fail("missing-dir no-op failed: the schema gained <ShareExperience> with no overlay dir present.");
            }

            // File path: an overlay FILE read from a temp dir must bind exactly like the in-memory form.
            string tempDir = Path.Combine(Path.GetTempPath(), "openwrath-overlay-selftest-" + Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(tempDir);
            try
            {
                File.WriteAllText(Path.Combine(tempDir, "authoring-completions.overlay.xml"), OverlayXml);
                XmlSchemaSet fromFile = LoadSet(OverlaySchemaXsd);
                SchemaSet.ApplyAuthoringSchemaOverlay(fromFile, tempDir);
                fromFile.Compile();
                if (Validate(fromFile, ExitPositionInstance).Count != 0)
                {
                    return Fail("overlay read from a *.overlay.xml file did not bind <ExitPosition>.");
                }
            }
            finally
            {
                Directory.Delete(tempDir, recursive: true);
            }

            Console.WriteLine("schema-selftest: PASS — authoring overlay binds <ShareExperience>/<ExitPosition> " +
                              "(rejected without it; idempotent; no-op on a missing dir; file + in-memory agree).");
            return 0;
        }

        // Guards SchemaSet.ReadSchema's case-insensitive include resolution (the fix for EA's 'includes/Ref.xsd' vs
        // 'Includes/' on a case-sensitive FS). Builds a tiny real schema tree on disk whose root includes one child
        // with MATCHING case (Sub/child.xsd) and one with MISMATCHED case (ref 'mix/other.xsd' while the dir is 'Mix'),
        // loads it cold through the production SchemaSet, and asserts BOTH included types resolve. No game data.
        private static int TestIncludeCaseResolution()
        {
            string root = System.IO.Path.Combine(System.IO.Path.GetTempPath(),
                "openwrath-schema-case-" + Guid.NewGuid().ToString("N"));
            System.IO.Directory.CreateDirectory(System.IO.Path.Combine(root, "Sub"));
            System.IO.Directory.CreateDirectory(System.IO.Path.Combine(root, "Mix"));   // on disk: capital 'Mix'
            try
            {
                const string header = "<?xml version='1.0'?>\n<xs:schema xmlns:xs='http://www.w3.org/2001/XMLSchema' "
                    + "targetNamespace='uri:ea.com:eala:asset' xmlns='uri:ea.com:eala:asset' elementFormDefault='qualified'>";
                System.IO.File.WriteAllText(System.IO.Path.Combine(root, "root.xsd"), header
                    + "<xs:include schemaLocation='Sub/child.xsd'/>"   // casing MATCHES the dir
                    + "<xs:include schemaLocation='mix/other.xsd'/>"   // casing MISMATCHES ('mix' vs 'Mix/')
                    + "<xs:complexType name='BaseAssetType'/><xs:complexType name='BaseInheritableAsset'/>"
                    + "<xs:simpleType name='AssetReference'><xs:restriction base='xs:string'/></xs:simpleType>"
                    + "<xs:simpleType name='WeakReference'><xs:restriction base='xs:string'/></xs:simpleType>"
                    + "<xs:simpleType name='FileReference'><xs:restriction base='xs:string'/></xs:simpleType>"
                    + "</xs:schema>");
                System.IO.File.WriteAllText(System.IO.Path.Combine(root, "Sub", "child.xsd"),
                    header + "<xs:complexType name='CaseMatchChild'/></xs:schema>");
                System.IO.File.WriteAllText(System.IO.Path.Combine(root, "Mix", "other.xsd"),
                    header + "<xs:complexType name='CaseMismatchChild'/></xs:schema>");

                BinaryAssetBuilder.Settings.Current = new BinaryAssetBuilder.Settings
                {
                    SchemaPath = System.IO.Path.Combine(root, "root.xsd"),
                    StringHashBinDescriptors = System.Array.Empty<BinaryAssetBuilder.StringHashBinDescriptor>(),
                };
                var set = new SchemaSet(false);   // cold load through ReadSchema's case-insensitive resolution
                if (set.GetXmlType("CaseMatchChild") is null)
                {
                    return Fail("case-match include (Sub/child.xsd) did not load — a casing-correct include regressed.");
                }
                if (set.GetXmlType("CaseMismatchChild") is null)
                {
                    return Fail("case-MISMATCH include ('mix/other.xsd' vs dir 'Mix/') did not resolve — ReadSchema "
                                + "case-insensitive resolution is not working (the includes/Ref.xsd -> Includes/ fix).");
                }
                Console.WriteLine("schema-selftest: PASS — ReadSchema resolves includes case-insensitively "
                                  + "('mix/other.xsd' -> 'Mix/', and casing-correct includes still load).");
                return 0;
            }
            finally
            {
                System.IO.Directory.Delete(root, recursive: true);
            }
        }

        private static XmlSchemaSet LoadOverlay(bool apply)
        {
            XmlSchemaSet set = LoadSet(OverlaySchemaXsd);
            if (apply)
            {
                SchemaSet.ApplyAuthoringSchemaOverlayFromXml(set, OverlayXml);
            }
            set.Compile();
            return set;
        }

        private static XmlSchemaSet LoadTexture(bool augment)
        {
            XmlSchemaSet set = LoadSet(TextureSchemaXsd);
            if (augment)
            {
                SchemaSet.AugmentRuntimeTexturePayload(set);
            }
            set.Compile();
            return set;
        }

        private static XmlSchemaSet LoadAnimation(bool augment)
        {
            XmlSchemaSet set = LoadSet(SchemaXsd);
            if (augment)
            {
                SchemaSet.AugmentRuntimeAnimationChannels(set);
            }
            set.Compile();
            return set;
        }

        private static XmlSchemaSet LoadMesh(bool augment)
        {
            XmlSchemaSet set = LoadSet(MeshSchemaXsd);
            if (augment)
            {
                SchemaSet.AugmentRuntimeMeshVertexData(set);
            }
            set.Compile();
            return set;
        }

        private static XmlSchemaSet LoadSet(string xsd)
        {
            XmlSchema schema;
            using (var reader = XmlReader.Create(new StringReader(xsd)))
            {
                schema = XmlSchema.Read(reader, null);
            }
            var set = new XmlSchemaSet();
            set.Add(schema);
            return set;
        }

        private static List<string> Validate(XmlSchemaSet schemas, string instanceXml)
        {
            var errors = new List<string>();
            var settings = new XmlReaderSettings { ValidationType = ValidationType.Schema };
            settings.Schemas = schemas;
            settings.ValidationEventHandler += (_, e) => errors.Add(e.Message);
            using var reader = XmlReader.Create(new StringReader(instanceXml), settings);
            while (reader.Read()) { }
            return errors;
        }

        private static int Fail(string message)
        {
            Console.Error.WriteLine("schema-selftest: FAIL — " + message);
            return 1;
        }
    }
}
