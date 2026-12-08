import Foundation
import Photos
import UniformTypeIdentifiers

struct BridgeError: LocalizedError {
    let message: String
    init(_ message: String) { self.message = message }
    var errorDescription: String? { message }
}

func authorize() throws {
    var status = PHPhotoLibrary.authorizationStatus(for: .readWrite)
    if status == .notDetermined {
        let wait = DispatchSemaphore(value: 0)
        PHPhotoLibrary.requestAuthorization(for: .readWrite) { result in
            status = result
            wait.signal()
        }
        wait.wait()
    }
    guard status == .authorized else {
        throw BridgeError("Full Photos access is required. Check System Settings > Privacy & Security > Photos.")
    }
}

func libraryID() throws -> String {
    let library = PHAssetCollection.fetchAssetCollections(with: .smartAlbum,
                                                         subtype: .smartAlbumUserLibrary, options: nil)
    guard library.count == 1, let id = library.firstObject?.localIdentifier else {
        throw BridgeError("Cannot identify the System Photo Library.")
    }
    return id
}

func album(_ id: String) throws -> PHAssetCollection {
    let matches = PHAssetCollection.fetchAssetCollections(withLocalIdentifiers: [id], options: nil)
    guard let collection = matches.firstObject, collection.assetCollectionType == .album,
          collection.assetCollectionSubtype == .albumRegular, collection.canPerform(.addContent) else {
        throw BridgeError("The selected Photos album is unavailable or read-only.")
    }
    return collection
}

func resource(_ asset: PHAsset) -> PHAssetResource? {
    let resources = PHAssetResource.assetResources(for: asset)
    guard resources.count == 1, let file = resources.first,
          let type = UTType(file.uniformTypeIdentifier) else { return nil }
    switch (file.type, URL(fileURLWithPath: file.originalFilename).pathExtension.lowercased()) {
    case (.photo, "jpeg"), (.photo, "jpg"): return type.conforms(to: .jpeg) ? file : nil
    case (.video, "mp4"): return type.conforms(to: .mpeg4Movie) ? file : nil
    default: return nil
    }
}

func execute(_ args: [String]) throws -> Any {
    if args == ["version"] { return ["protocol": 1] }
    try authorize()
    let identity = try libraryID()
    if args == ["albums"] {
        let result = PHAssetCollection.fetchAssetCollections(with: .album, subtype: .albumRegular, options: nil)
        var albums = [[String: String]]()
        result.enumerateObjects { collection, _, _ in
            if collection.canPerform(.addContent) {
                albums.append(["id": collection.localIdentifier, "title": collection.localizedTitle ?? ""])
            }
        }
        return ["library": identity, "albums": albums] as [String: Any]
    }
    guard args.count >= 3, args[1] == identity else {
        throw BridgeError("Photos library identity changed. List albums and check the pairing.")
    }
    let collection = try album(args[2])
    switch (args[0], args.count) {
    case ("members", 3):
        var members = [String: String]()
        PHAsset.fetchAssets(in: collection, options: nil).enumerateObjects { asset, _, _ in
            // Keep unsupported members visible to reconciliation, with no supported suffix.
            members[asset.localIdentifier] = resource(asset)?.originalFilename ?? "Unsupported Photos resource"
        }
        return members
    case ("download", 5):
        let options = PHFetchOptions()
        options.predicate = NSPredicate(format: "localIdentifier == %@", args[3])
        guard let asset = PHAsset.fetchAssets(in: collection, options: options).firstObject,
              let file = resource(asset) else { throw BridgeError("Source asset is unavailable or unsupported.") }
        let request = PHAssetResourceRequestOptions()
        request.isNetworkAccessAllowed = true
        let destination = URL(fileURLWithPath: args[4])
        let wait = DispatchSemaphore(value: 0)
        var failure: Error?
        PHAssetResourceManager.default().writeData(for: file, toFile: destination, options: request) { error in
            failure = error
            wait.signal()
        }
        wait.wait()
        if failure != nil { throw BridgeError("Original could not be downloaded from Photos. Check iCloud connectivity.") }
        if let date = asset.creationDate {
            try FileManager.default.setAttributes([.modificationDate: date], ofItemAtPath: destination.path)
        }
        return ["ok": true]
    case ("upload", 5):
        let url = URL(fileURLWithPath: args[3])
        let name = args[4]
        let ext = URL(fileURLWithPath: name).pathExtension.lowercased()
        guard ["jpg", "jpeg", "mp4"].contains(ext) else { throw BridgeError("Unsupported upload type.") }
        var id: String?
        try PHPhotoLibrary.shared().performChangesAndWait {
            let create = PHAssetCreationRequest.forAsset()
            let options = PHAssetResourceCreationOptions()
            options.originalFilename = name
            options.uniformTypeIdentifier = ext == "mp4" ? UTType.mpeg4Movie.identifier : UTType.jpeg.identifier
            create.addResource(with: ext == "mp4" ? .video : .photo, fileURL: url, options: options)
            id = create.placeholderForCreatedAsset?.localIdentifier
        }
        guard let id = id else { throw BridgeError("Photos did not return the created asset ID.") }
        return ["id": id]
    case ("attach", 4):
        let assets = PHAsset.fetchAssets(withLocalIdentifiers: [args[3]], options: nil)
        guard assets.count == 1 else { throw BridgeError("Uploaded asset unavailable.") }
        let filter = PHFetchOptions()
        filter.predicate = NSPredicate(format: "localIdentifier == %@", args[3])
        if PHAsset.fetchAssets(in: collection, options: filter).count == 0 {
            var requested = false
            try PHPhotoLibrary.shared().performChangesAndWait {
                if let change = PHAssetCollectionChangeRequest(for: collection) {
                    change.addAssets(assets)
                    requested = true
                }
            }
            guard requested else { throw BridgeError("Could not attach asset to the album.") }
        }
        return ["ok": true]
    default: throw BridgeError("Unknown Photos bridge command.")
    }
}

DispatchQueue.global().async {
    do {
        let value = try execute(Array(CommandLine.arguments.dropFirst()))
        FileHandle.standardOutput.write(try JSONSerialization.data(withJSONObject: value))
        exit(0)
    } catch {
        let message = (error as? BridgeError)?.message ?? "Photos operation failed. Check library access and available storage."
        FileHandle.standardError.write(Data((message + "\n").utf8))
        exit(1)
    }
}
dispatchMain()
