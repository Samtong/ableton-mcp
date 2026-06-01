# AbletonMCP/init.py
from __future__ import absolute_import, print_function, unicode_literals

from _Framework.ControlSurface import ControlSurface
import socket
import json
import threading
import time
import traceback

# Change queue import for Python 2
try:
    import Queue as queue  # Python 2
except ImportError:
    import queue  # Python 3

# Constants for socket communication
DEFAULT_PORT = 9877
HOST = "localhost"

def create_instance(c_instance):
    """Create and return the AbletonMCP script instance"""
    return AbletonMCP(c_instance)

class AbletonMCP(ControlSurface):
    """AbletonMCP Remote Script for Ableton Live"""
    
    def __init__(self, c_instance):
        """Initialize the control surface"""
        ControlSurface.__init__(self, c_instance)
        self.log_message("AbletonMCP Remote Script initializing...")
        
        # Socket server for communication
        self.server = None
        self.client_threads = []
        self.server_thread = None
        self.running = False
        
        # Cache the song reference for easier access
        self._song = self.song()
        
        # Start the socket server
        self.start_server()
        
        self.log_message("AbletonMCP initialized")
        
        # Show a message in Ableton
        self.show_message("AbletonMCP: Listening for commands on port " + str(DEFAULT_PORT))
    
    def disconnect(self):
        """Called when Ableton closes or the control surface is removed"""
        self.log_message("AbletonMCP disconnecting...")
        self.running = False
        
        # Stop the server
        if self.server:
            try:
                self.server.close()
            except:
                pass
        
        # Wait for the server thread to exit
        if self.server_thread and self.server_thread.is_alive():
            self.server_thread.join(1.0)
            
        # Clean up any client threads
        for client_thread in self.client_threads[:]:
            if client_thread.is_alive():
                # We don't join them as they might be stuck
                self.log_message("Client thread still alive during disconnect")
        
        ControlSurface.disconnect(self)
        self.log_message("AbletonMCP disconnected")
    
    def start_server(self):
        """Start the socket server in a separate thread"""
        try:
            self.server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self.server.bind((HOST, DEFAULT_PORT))
            self.server.listen(5)  # Allow up to 5 pending connections
            
            self.running = True
            self.server_thread = threading.Thread(target=self._server_thread)
            self.server_thread.daemon = True
            self.server_thread.start()
            
            self.log_message("Server started on port " + str(DEFAULT_PORT))
        except Exception as e:
            self.log_message("Error starting server: " + str(e))
            self.show_message("AbletonMCP: Error starting server - " + str(e))
    
    def _server_thread(self):
        """Server thread implementation - handles client connections"""
        try:
            self.log_message("Server thread started")
            # Set a timeout to allow regular checking of running flag
            self.server.settimeout(1.0)
            
            while self.running:
                try:
                    # Accept connections with timeout
                    client, address = self.server.accept()
                    self.log_message("Connection accepted from " + str(address))
                    self.show_message("AbletonMCP: Client connected")
                    
                    # Handle client in a separate thread
                    client_thread = threading.Thread(
                        target=self._handle_client,
                        args=(client,)
                    )
                    client_thread.daemon = True
                    client_thread.start()
                    
                    # Keep track of client threads
                    self.client_threads.append(client_thread)
                    
                    # Clean up finished client threads
                    self.client_threads = [t for t in self.client_threads if t.is_alive()]
                    
                except socket.timeout:
                    # No connection yet, just continue
                    continue
                except Exception as e:
                    if self.running:  # Only log if still running
                        self.log_message("Server accept error: " + str(e))
                    time.sleep(0.5)
            
            self.log_message("Server thread stopped")
        except Exception as e:
            self.log_message("Server thread error: " + str(e))
    
    def _handle_client(self, client):
        """Handle communication with a connected client"""
        self.log_message("Client handler started")
        client.settimeout(None)  # No timeout for client socket
        buffer = ''  # Changed from b'' to '' for Python 2
        
        try:
            while self.running:
                try:
                    # Receive data
                    data = client.recv(8192)
                    
                    if not data:
                        # Client disconnected
                        self.log_message("Client disconnected")
                        break
                    
                    # Accumulate data in buffer with explicit encoding/decoding
                    try:
                        # Python 3: data is bytes, decode to string
                        buffer += data.decode('utf-8')
                    except AttributeError:
                        # Python 2: data is already string
                        buffer += data
                    
                    try:
                        # Try to parse command from buffer
                        command = json.loads(buffer)  # Removed decode('utf-8')
                        buffer = ''  # Clear buffer after successful parse
                        
                        self.log_message("Received command: " + str(command.get("type", "unknown")))
                        
                        # Process the command and get response
                        response = self._process_command(command)
                        
                        # Send the response with explicit encoding
                        try:
                            # Python 3: encode string to bytes
                            client.sendall(json.dumps(response).encode('utf-8'))
                        except AttributeError:
                            # Python 2: string is already bytes
                            client.sendall(json.dumps(response))
                    except ValueError:
                        # Incomplete data, wait for more
                        continue
                        
                except Exception as e:
                    self.log_message("Error handling client data: " + str(e))
                    self.log_message(traceback.format_exc())
                    
                    # Send error response if possible
                    error_response = {
                        "status": "error",
                        "message": str(e)
                    }
                    try:
                        # Python 3: encode string to bytes
                        client.sendall(json.dumps(error_response).encode('utf-8'))
                    except AttributeError:
                        # Python 2: string is already bytes
                        client.sendall(json.dumps(error_response))
                    except:
                        # If we can't send the error, the connection is probably dead
                        break
                    
                    # For serious errors, break the loop
                    if not isinstance(e, ValueError):
                        break
        except Exception as e:
            self.log_message("Error in client handler: " + str(e))
        finally:
            try:
                client.close()
            except:
                pass
            self.log_message("Client handler stopped")
    
    def _process_command(self, command):
        """Process a command from the client and return a response"""
        command_type = command.get("type", "")
        params = command.get("params", {})
        
        # Initialize response
        response = {
            "status": "success",
            "result": {}
        }
        
        try:
            # Route the command to the appropriate handler
            if command_type == "get_session_info":
                response["result"] = self._get_session_info()
            elif command_type == "get_track_info":
                track_index = params.get("track_index", 0)
                response["result"] = self._get_track_info(track_index)
            # Commands that modify Live's state should be scheduled on the main thread
            elif command_type in ["create_midi_track", "set_track_name",
                                 "create_clip", "add_notes_to_clip", "set_clip_name",
                                 "set_tempo", "fire_clip", "stop_clip",
                                 "start_playback", "stop_playback", "load_browser_item",
                                 "load_instrument_or_effect",
                                 "set_device_parameter", "get_device_parameters",
                                 "duplicate_track", "delete_device", "delete_track",
                                 "set_track_volume", "set_track_pan",
                                 "set_input_routing", "set_output_routing",
                                 "set_monitoring_state", "group_tracks",
                                 "list_input_routing_types", "list_output_routing_types",
                                 "get_device_parameter_display",
                                 "get_track_output_meter",
                                 "get_master_output_meter"]:
                # Use a thread-safe approach with a response queue
                response_queue = queue.Queue()
                
                # Define a function to execute on the main thread
                def main_thread_task():
                    try:
                        result = None
                        if command_type == "create_midi_track":
                            index = params.get("index", -1)
                            result = self._create_midi_track(index)
                        elif command_type == "set_track_name":
                            track_index = params.get("track_index", 0)
                            name = params.get("name", "")
                            result = self._set_track_name(track_index, name)
                        elif command_type == "create_clip":
                            track_index = params.get("track_index", 0)
                            clip_index = params.get("clip_index", 0)
                            length = params.get("length", 4.0)
                            result = self._create_clip(track_index, clip_index, length)
                        elif command_type == "add_notes_to_clip":
                            track_index = params.get("track_index", 0)
                            clip_index = params.get("clip_index", 0)
                            notes = params.get("notes", [])
                            result = self._add_notes_to_clip(track_index, clip_index, notes)
                        elif command_type == "set_clip_name":
                            track_index = params.get("track_index", 0)
                            clip_index = params.get("clip_index", 0)
                            name = params.get("name", "")
                            result = self._set_clip_name(track_index, clip_index, name)
                        elif command_type == "set_tempo":
                            tempo = params.get("tempo", 120.0)
                            result = self._set_tempo(tempo)
                        elif command_type == "fire_clip":
                            track_index = params.get("track_index", 0)
                            clip_index = params.get("clip_index", 0)
                            result = self._fire_clip(track_index, clip_index)
                        elif command_type == "stop_clip":
                            track_index = params.get("track_index", 0)
                            clip_index = params.get("clip_index", 0)
                            result = self._stop_clip(track_index, clip_index)
                        elif command_type == "start_playback":
                            result = self._start_playback()
                        elif command_type == "stop_playback":
                            result = self._stop_playback()
                        elif command_type == "load_instrument_or_effect":
                            track_index = params.get("track_index", 0)
                            uri = params.get("uri", "")
                            result = self._load_instrument_or_effect(track_index, uri)
                        elif command_type == "load_browser_item":
                            track_index = params.get("track_index", 0)
                            item_uri = params.get("item_uri", "")
                            result = self._load_browser_item(track_index, item_uri)
                        elif command_type == "get_device_parameters":
                            track_index = params.get("track_index", 0)
                            device_index = params.get("device_index", 0)
                            result = self._get_device_parameters(track_index, device_index)
                        elif command_type == "set_device_parameter":
                            track_index = params.get("track_index", 0)
                            device_index = params.get("device_index", 0)
                            param_index = params.get("param_index", None)
                            param_name = params.get("param_name", None)
                            value = params.get("value", 0.0)
                            result = self._set_device_parameter(track_index, device_index, param_index, param_name, value)
                        elif command_type == "duplicate_track":
                            track_index = params.get("track_index", 0)
                            result = self._duplicate_track(track_index)
                        elif command_type == "delete_device":
                            track_index = params.get("track_index", 0)
                            device_index = params.get("device_index", 0)
                            result = self._delete_device(track_index, device_index)
                        elif command_type == "delete_track":
                            track_index = params.get("track_index", 0)
                            result = self._delete_track(track_index)
                        elif command_type == "set_track_volume":
                            track_index = params.get("track_index", 0)
                            db = params.get("db", 0.0)
                            result = self._set_track_volume(track_index, db)
                        elif command_type == "set_track_pan":
                            track_index = params.get("track_index", 0)
                            pan = params.get("pan", 0.0)
                            result = self._set_track_pan(track_index, pan)
                        elif command_type == "set_input_routing":
                            track_index = params.get("track_index", 0)
                            type_name = params.get("type_name", None)
                            channel_name = params.get("channel_name", None)
                            result = self._set_input_routing(track_index, type_name, channel_name)
                        elif command_type == "set_output_routing":
                            track_index = params.get("track_index", 0)
                            type_name = params.get("type_name", None)
                            channel_name = params.get("channel_name", None)
                            result = self._set_output_routing(track_index, type_name, channel_name)
                        elif command_type == "set_monitoring_state":
                            track_index = params.get("track_index", 0)
                            state = params.get("state", 1)  # 0=In, 1=Auto, 2=Off
                            result = self._set_monitoring_state(track_index, state)
                        elif command_type == "group_tracks":
                            track_indices = params.get("track_indices", [])
                            result = self._group_tracks(track_indices)
                        elif command_type == "list_input_routing_types":
                            track_index = params.get("track_index", 0)
                            result = self._list_input_routing_types(track_index)
                        elif command_type == "list_output_routing_types":
                            track_index = params.get("track_index", 0)
                            result = self._list_output_routing_types(track_index)
                        elif command_type == "get_device_parameter_display":
                            track_index = params.get("track_index", 0)
                            device_index = params.get("device_index", 0)
                            result = self._get_device_parameter_display(track_index, device_index)
                        elif command_type == "get_track_output_meter":
                            track_index = params.get("track_index", 0)
                            result = self._get_track_output_meter(track_index)
                        elif command_type == "get_master_output_meter":
                            result = self._get_master_output_meter()

                        # Put the result in the queue
                        response_queue.put({"status": "success", "result": result})
                    except Exception as e:
                        self.log_message("Error in main thread task: " + str(e))
                        self.log_message(traceback.format_exc())
                        response_queue.put({"status": "error", "message": str(e)})
                
                # Schedule the task to run on the main thread
                try:
                    self.schedule_message(0, main_thread_task)
                except AssertionError:
                    # If we're already on the main thread, execute directly
                    main_thread_task()
                
                # Wait for the response with a timeout
                try:
                    task_response = response_queue.get(timeout=10.0)
                    if task_response.get("status") == "error":
                        response["status"] = "error"
                        response["message"] = task_response.get("message", "Unknown error")
                    else:
                        response["result"] = task_response.get("result", {})
                except queue.Empty:
                    response["status"] = "error"
                    response["message"] = "Timeout waiting for operation to complete"
            elif command_type == "get_browser_item":
                uri = params.get("uri", None)
                path = params.get("path", None)
                response["result"] = self._get_browser_item(uri, path)
            elif command_type == "get_browser_categories":
                category_type = params.get("category_type", "all")
                response["result"] = self._get_browser_categories(category_type)
            elif command_type == "get_browser_items":
                path = params.get("path", "")
                item_type = params.get("item_type", "all")
                response["result"] = self._get_browser_items(path, item_type)
            # Add the new browser commands
            elif command_type == "get_browser_tree":
                category_type = params.get("category_type", "all")
                response["result"] = self.get_browser_tree(category_type)
            elif command_type == "get_browser_items_at_path":
                path = params.get("path", "")
                response["result"] = self.get_browser_items_at_path(path)
            elif command_type == "get_scenes":
                response["result"] = self._get_scenes()
            elif command_type == "get_clip_notes":
                track_index = params.get("track_index", 0)
                clip_index = params.get("clip_index", 0)
                response["result"] = self._get_clip_notes(track_index, clip_index)
            elif command_type == "get_clip_full_info":
                track_index = params.get("track_index", 0)
                clip_index = params.get("clip_index", 0)
                response["result"] = self._get_clip_full_info(track_index, clip_index)
            elif command_type == "get_return_tracks":
                response["result"] = self._get_return_tracks()
            elif command_type == "get_master_info":
                response["result"] = self._get_master_info()
            elif command_type == "get_drum_pads":
                track_index = params.get("track_index", 0)
                device_index = params.get("device_index", 0)
                response["result"] = self._get_drum_pads(track_index, device_index)
            elif command_type == "get_device_full":
                track_index = params.get("track_index", 0)
                device_index = params.get("device_index", 0)
                response["result"] = self._get_device_full(track_index, device_index)
            else:
                response["status"] = "error"
                response["message"] = "Unknown command: " + command_type
        except Exception as e:
            self.log_message("Error processing command: " + str(e))
            self.log_message(traceback.format_exc())
            response["status"] = "error"
            response["message"] = str(e)
        
        return response
    
    # Command implementations
    
    def _get_session_info(self):
        """Get information about the current session"""
        try:
            result = {
                "tempo": self._song.tempo,
                "signature_numerator": self._song.signature_numerator,
                "signature_denominator": self._song.signature_denominator,
                "track_count": len(self._song.tracks),
                "return_track_count": len(self._song.return_tracks),
                "master_track": {
                    "name": "Master",
                    "volume": self._song.master_track.mixer_device.volume.value,
                    "panning": self._song.master_track.mixer_device.panning.value
                }
            }
            return result
        except Exception as e:
            self.log_message("Error getting session info: " + str(e))
            raise
    
    def _get_track_info(self, track_index):
        """Get information about a track"""
        try:
            if track_index < 0 or track_index >= len(self._song.tracks):
                raise IndexError("Track index out of range")
            
            track = self._song.tracks[track_index]
            
            # Get clip slots
            clip_slots = []
            for slot_index, slot in enumerate(track.clip_slots):
                clip_info = None
                if slot.has_clip:
                    clip = slot.clip
                    clip_info = {
                        "name": clip.name,
                        "length": clip.length,
                        "is_playing": clip.is_playing,
                        "is_recording": clip.is_recording
                    }
                
                clip_slots.append({
                    "index": slot_index,
                    "has_clip": slot.has_clip,
                    "clip": clip_info
                })
            
            # Get devices
            devices = []
            for device_index, device in enumerate(track.devices):
                devices.append({
                    "index": device_index,
                    "name": device.name,
                    "class_name": device.class_name,
                    "type": self._get_device_type(device)
                })
            
            def _safe(getter, default=None):
                try:
                    return getter()
                except Exception:
                    return default

            result = {
                "index": track_index,
                "name": track.name,
                "is_audio_track": _safe(lambda: track.has_audio_input, False),
                "is_midi_track": _safe(lambda: track.has_midi_input, False),
                "is_group_track": _safe(lambda: track.is_foldable, False),
                "mute": _safe(lambda: track.mute),
                "solo": _safe(lambda: track.solo),
                "arm": _safe(lambda: track.arm),
                "volume": _safe(lambda: track.mixer_device.volume.value),
                "panning": _safe(lambda: track.mixer_device.panning.value),
                "clip_slots": clip_slots,
                "devices": devices
            }
            return result
        except Exception as e:
            self.log_message("Error getting track info: " + str(e))
            raise
    
    def _create_midi_track(self, index):
        """Create a new MIDI track at the specified index"""
        try:
            # Create the track
            self._song.create_midi_track(index)
            
            # Get the new track
            new_track_index = len(self._song.tracks) - 1 if index == -1 else index
            new_track = self._song.tracks[new_track_index]
            
            result = {
                "index": new_track_index,
                "name": new_track.name
            }
            return result
        except Exception as e:
            self.log_message("Error creating MIDI track: " + str(e))
            raise
    
    
    def _set_track_name(self, track_index, name):
        """Set the name of a track"""
        try:
            if track_index < 0 or track_index >= len(self._song.tracks):
                raise IndexError("Track index out of range")
            
            # Set the name
            track = self._song.tracks[track_index]
            track.name = name
            
            result = {
                "name": track.name
            }
            return result
        except Exception as e:
            self.log_message("Error setting track name: " + str(e))
            raise
    
    def _create_clip(self, track_index, clip_index, length):
        """Create a new MIDI clip in the specified track and clip slot"""
        try:
            if track_index < 0 or track_index >= len(self._song.tracks):
                raise IndexError("Track index out of range")
            
            track = self._song.tracks[track_index]
            
            if clip_index < 0 or clip_index >= len(track.clip_slots):
                raise IndexError("Clip index out of range")
            
            clip_slot = track.clip_slots[clip_index]
            
            # Check if the clip slot already has a clip
            if clip_slot.has_clip:
                raise Exception("Clip slot already has a clip")
            
            # Create the clip
            clip_slot.create_clip(length)
            
            result = {
                "name": clip_slot.clip.name,
                "length": clip_slot.clip.length
            }
            return result
        except Exception as e:
            self.log_message("Error creating clip: " + str(e))
            raise
    
    def _add_notes_to_clip(self, track_index, clip_index, notes):
        """Add MIDI notes to a clip"""
        try:
            if track_index < 0 or track_index >= len(self._song.tracks):
                raise IndexError("Track index out of range")
            
            track = self._song.tracks[track_index]
            
            if clip_index < 0 or clip_index >= len(track.clip_slots):
                raise IndexError("Clip index out of range")
            
            clip_slot = track.clip_slots[clip_index]
            
            if not clip_slot.has_clip:
                raise Exception("No clip in slot")
            
            clip = clip_slot.clip
            
            # Convert note data to Live's format
            live_notes = []
            for note in notes:
                pitch = note.get("pitch", 60)
                start_time = note.get("start_time", 0.0)
                duration = note.get("duration", 0.25)
                velocity = note.get("velocity", 100)
                mute = note.get("mute", False)
                
                live_notes.append((pitch, start_time, duration, velocity, mute))
            
            # Add the notes
            clip.set_notes(tuple(live_notes))
            
            result = {
                "note_count": len(notes)
            }
            return result
        except Exception as e:
            self.log_message("Error adding notes to clip: " + str(e))
            raise
    
    def _set_clip_name(self, track_index, clip_index, name):
        """Set the name of a clip"""
        try:
            if track_index < 0 or track_index >= len(self._song.tracks):
                raise IndexError("Track index out of range")
            
            track = self._song.tracks[track_index]
            
            if clip_index < 0 or clip_index >= len(track.clip_slots):
                raise IndexError("Clip index out of range")
            
            clip_slot = track.clip_slots[clip_index]
            
            if not clip_slot.has_clip:
                raise Exception("No clip in slot")
            
            clip = clip_slot.clip
            clip.name = name
            
            result = {
                "name": clip.name
            }
            return result
        except Exception as e:
            self.log_message("Error setting clip name: " + str(e))
            raise
    
    def _set_tempo(self, tempo):
        """Set the tempo of the session"""
        try:
            self._song.tempo = tempo
            
            result = {
                "tempo": self._song.tempo
            }
            return result
        except Exception as e:
            self.log_message("Error setting tempo: " + str(e))
            raise
    
    def _fire_clip(self, track_index, clip_index):
        """Fire a clip"""
        try:
            if track_index < 0 or track_index >= len(self._song.tracks):
                raise IndexError("Track index out of range")
            
            track = self._song.tracks[track_index]
            
            if clip_index < 0 or clip_index >= len(track.clip_slots):
                raise IndexError("Clip index out of range")
            
            clip_slot = track.clip_slots[clip_index]
            
            if not clip_slot.has_clip:
                raise Exception("No clip in slot")
            
            clip_slot.fire()
            
            result = {
                "fired": True
            }
            return result
        except Exception as e:
            self.log_message("Error firing clip: " + str(e))
            raise
    
    def _stop_clip(self, track_index, clip_index):
        """Stop a clip"""
        try:
            if track_index < 0 or track_index >= len(self._song.tracks):
                raise IndexError("Track index out of range")
            
            track = self._song.tracks[track_index]
            
            if clip_index < 0 or clip_index >= len(track.clip_slots):
                raise IndexError("Clip index out of range")
            
            clip_slot = track.clip_slots[clip_index]
            
            clip_slot.stop()
            
            result = {
                "stopped": True
            }
            return result
        except Exception as e:
            self.log_message("Error stopping clip: " + str(e))
            raise
    
    
    def _start_playback(self):
        """Start playing the session"""
        try:
            self._song.start_playing()
            
            result = {
                "playing": self._song.is_playing
            }
            return result
        except Exception as e:
            self.log_message("Error starting playback: " + str(e))
            raise
    
    def _stop_playback(self):
        """Stop playing the session"""
        try:
            self._song.stop_playing()
            
            result = {
                "playing": self._song.is_playing
            }
            return result
        except Exception as e:
            self.log_message("Error stopping playback: " + str(e))
            raise
    
    def _get_browser_item(self, uri, path):
        """Get a browser item by URI or path"""
        try:
            # Access the application's browser instance instead of creating a new one
            app = self.application()
            if not app:
                raise RuntimeError("Could not access Live application")
                
            result = {
                "uri": uri,
                "path": path,
                "found": False
            }
            
            # Try to find by URI first if provided
            if uri:
                item = self._find_browser_item_by_uri(app.browser, uri)
                if item:
                    result["found"] = True
                    result["item"] = {
                        "name": item.name,
                        "is_folder": item.is_folder,
                        "is_device": item.is_device,
                        "is_loadable": item.is_loadable,
                        "uri": item.uri
                    }
                    return result
            
            # If URI not provided or not found, try by path
            if path:
                # Parse the path and navigate to the specified item
                path_parts = path.split("/")
                
                # Determine the root based on the first part
                current_item = None
                if path_parts[0].lower() == "nstruments":
                    current_item = app.browser.instruments
                elif path_parts[0].lower() == "sounds":
                    current_item = app.browser.sounds
                elif path_parts[0].lower() == "drums":
                    current_item = app.browser.drums
                elif path_parts[0].lower() == "audio_effects":
                    current_item = app.browser.audio_effects
                elif path_parts[0].lower() == "midi_effects":
                    current_item = app.browser.midi_effects
                else:
                    # Default to instruments if not specified
                    current_item = app.browser.instruments
                    # Don't skip the first part in this case
                    path_parts = ["instruments"] + path_parts
                
                # Navigate through the path
                for i in range(1, len(path_parts)):
                    part = path_parts[i]
                    if not part:  # Skip empty parts
                        continue
                    
                    found = False
                    for child in current_item.children:
                        if child.name.lower() == part.lower():
                            current_item = child
                            found = True
                            break
                    
                    if not found:
                        result["error"] = "Path part '{0}' not found".format(part)
                        return result
                
                # Found the item
                result["found"] = True
                result["item"] = {
                    "name": current_item.name,
                    "is_folder": current_item.is_folder,
                    "is_device": current_item.is_device,
                    "is_loadable": current_item.is_loadable,
                    "uri": current_item.uri
                }
            
            return result
        except Exception as e:
            self.log_message("Error getting browser item: " + str(e))
            self.log_message(traceback.format_exc())
            raise   
    
    
    
    def _load_browser_item(self, track_index, item_uri):
        """Load a browser item onto a track by its URI"""
        try:
            if track_index < 0 or track_index >= len(self._song.tracks):
                raise IndexError("Track index out of range")
            
            track = self._song.tracks[track_index]
            
            # Access the application's browser instance instead of creating a new one
            app = self.application()
            
            # Find the browser item by URI
            item = self._find_browser_item_by_uri(app.browser, item_uri)
            
            if not item:
                raise ValueError("Browser item with URI '{0}' not found".format(item_uri))
            
            # Select the track
            self._song.view.selected_track = track
            
            # Load the item
            app.browser.load_item(item)
            
            result = {
                "loaded": True,
                "item_name": item.name,
                "track_name": track.name,
                "uri": item_uri
            }
            return result
        except Exception as e:
            self.log_message("Error loading browser item: {0}".format(str(e)))
            self.log_message(traceback.format_exc())
            raise
    
    def _find_browser_item_by_uri(self, browser_or_item, uri, max_depth=10, current_depth=0):
        """Find a browser item by its URI"""
        try:
            # Check if this is the item we're looking for
            if hasattr(browser_or_item, 'uri') and browser_or_item.uri == uri:
                return browser_or_item
            
            # Stop recursion if we've reached max depth
            if current_depth >= max_depth:
                return None
            
            # Check if this is a browser with root categories
            if hasattr(browser_or_item, 'instruments'):
                # Check all main categories including plugins
                categories = []
                for cat_name in ['instruments', 'sounds', 'drums', 'audio_effects', 'midi_effects', 'plugins', 'packs', 'user_library']:
                    if hasattr(browser_or_item, cat_name):
                        try:
                            categories.append(getattr(browser_or_item, cat_name))
                        except:
                            pass
                
                for category in categories:
                    item = self._find_browser_item_by_uri(category, uri, max_depth, current_depth + 1)
                    if item:
                        return item
                
                return None
            
            # Check if this item has children
            if hasattr(browser_or_item, 'children') and browser_or_item.children:
                for child in browser_or_item.children:
                    item = self._find_browser_item_by_uri(child, uri, max_depth, current_depth + 1)
                    if item:
                        return item
            
            return None
        except Exception as e:
            self.log_message("Error finding browser item by URI: {0}".format(str(e)))
            return None
    
    # Helper methods
    
    def _get_device_parameters(self, track_index, device_index):
        """Get all parameters of a device on a track"""
        try:
            if track_index < 0 or track_index >= len(self._song.tracks):
                raise IndexError("Track index out of range")
            track = self._song.tracks[track_index]
            if device_index < 0 or device_index >= len(track.devices):
                raise IndexError("Device index out of range")
            device = track.devices[device_index]
            parameters = []
            for i, param in enumerate(device.parameters):
                try:
                    parameters.append({
                        "index": i,
                        "name": param.name,
                        "value": param.value,
                        "min": param.min,
                        "max": param.max,
                        "is_quantized": param.is_quantized
                    })
                except Exception as pe:
                    self.log_message("Error reading param {0}: {1}".format(i, str(pe)))
            return {
                "track_index": track_index,
                "device_index": device_index,
                "device_name": device.name,
                "class_name": device.class_name,
                "parameters": parameters
            }
        except Exception as e:
            self.log_message("Error getting device parameters: " + str(e))
            raise

    def _set_device_parameter(self, track_index, device_index, param_index, param_name, value):
        """Set a parameter value on a device"""
        try:
            if track_index < 0 or track_index >= len(self._song.tracks):
                raise IndexError("Track index out of range")
            track = self._song.tracks[track_index]
            if device_index < 0 or device_index >= len(track.devices):
                raise IndexError("Device index out of range")
            device = track.devices[device_index]
            param = None
            if param_index is not None:
                if param_index < 0 or param_index >= len(device.parameters):
                    raise IndexError("Parameter index out of range: {0} (device has {1} params)".format(param_index, len(device.parameters)))
                param = device.parameters[param_index]
            elif param_name is not None:
                for p in device.parameters:
                    if p.name.lower() == param_name.lower():
                        param = p
                        break
                if param is None:
                    raise ValueError("Parameter '{0}' not found".format(param_name))
            else:
                raise ValueError("Either param_index or param_name must be provided")
            clamped = max(param.min, min(param.max, float(value)))
            param.value = clamped
            return {"name": param.name, "value": param.value, "min": param.min, "max": param.max}
        except Exception as e:
            self.log_message("Error setting device parameter: " + str(e))
            raise

    def _duplicate_track(self, track_index):
        """Duplicate a track by index. Returns the new track index."""
        try:
            if track_index < 0 or track_index >= len(self._song.tracks):
                raise IndexError("Track index out of range")
            self._song.duplicate_track(track_index)
            new_index = track_index + 1
            new_track = self._song.tracks[new_index]
            return {"new_index": new_index, "name": new_track.name}
        except Exception as e:
            self.log_message("Error duplicating track: " + str(e))
            raise

    def _delete_device(self, track_index, device_index):
        """Delete a device on a track."""
        try:
            if track_index < 0 or track_index >= len(self._song.tracks):
                raise IndexError("Track index out of range")
            track = self._song.tracks[track_index]
            if device_index < 0 or device_index >= len(track.devices):
                raise IndexError("Device index out of range")
            removed = track.devices[device_index].name
            track.delete_device(device_index)
            return {"deleted": removed, "remaining": len(track.devices)}
        except Exception as e:
            self.log_message("Error deleting device: " + str(e))
            raise

    def _delete_track(self, track_index):
        """Delete a track by index."""
        try:
            if track_index < 0 or track_index >= len(self._song.tracks):
                raise IndexError("Track index out of range")
            name = self._song.tracks[track_index].name
            self._song.delete_track(track_index)
            return {"deleted": name}
        except Exception as e:
            self.log_message("Error deleting track: " + str(e))
            raise

    def _set_track_volume(self, track_index, db):
        """Set track volume in dB. Live volume is 0-1 normalized; 0.85 = 0dB."""
        try:
            if track_index < 0 or track_index >= len(self._song.tracks):
                raise IndexError("Track index out of range")
            track = self._song.tracks[track_index]
            vol_param = track.mixer_device.volume
            # Live mixer volume is 0..1; need conversion. Use display value.
            # Workaround: try to set via str_for_value reverse, or use linear approx.
            # Simpler: use the parameter directly with a calibrated mapping.
            # Live's mapping is non-linear. Use approximate inverse:
            # 0 = -inf, 0.85 = 0dB, 1.0 = +6dB
            import math
            if db <= -70:
                v = 0.0
            elif db >= 6:
                v = 1.0
            else:
                # Empirical mapping: dB = 70*v - 59.5 isn't right. Use Ableton's curve:
                # Approximation: v = (db + 60) / 66 for db in [-60, +6]
                # But Ableton's actual is more complex. Use this empirical fit:
                # 0.85 -> 0, 0.5 -> -12, 0.3 -> -24, 0.1 -> -42
                # Linear in dB: v = 0.85 * (1 + db/12)^... too complex
                # Just use a piecewise mapping anchored at known points
                # 0dB=0.85, +6dB=1.0, -6dB=0.7, -12dB=0.55, -24dB=0.32, -36dB=0.18, -inf~0
                anchors = [(-70,0.0),(-36,0.18),(-24,0.32),(-18,0.42),(-12,0.55),(-6,0.7),(0,0.85),(6,1.0)]
                for i in range(len(anchors)-1):
                    d0,v0 = anchors[i]; d1,v1 = anchors[i+1]
                    if d0 <= db <= d1:
                        t = (db - d0) / (d1 - d0)
                        v = v0 + t * (v1 - v0)
                        break
                else:
                    v = 0.85
            vol_param.value = max(0.0, min(1.0, v))
            return {"db_requested": db, "value_set": vol_param.value, "display": str(vol_param)}
        except Exception as e:
            self.log_message("Error setting track volume: " + str(e))
            raise

    def _set_track_pan(self, track_index, pan):
        """Set track pan -1 (L) to +1 (R)."""
        try:
            track = self._song.tracks[track_index]
            track.mixer_device.panning.value = max(-1.0, min(1.0, float(pan)))
            return {"pan": track.mixer_device.panning.value}
        except Exception as e:
            self.log_message("Error setting track pan: " + str(e))
            raise

    def _list_input_routing_types(self, track_index):
        """List available input routing types for a track."""
        try:
            track = self._song.tracks[track_index]
            types = []
            for t in track.available_input_routing_types:
                types.append({"display_name": t.display_name})
            channels = []
            for c in track.available_input_routing_channels:
                channels.append({"display_name": c.display_name})
            current_t = track.input_routing_type.display_name if track.input_routing_type else None
            current_c = track.input_routing_channel.display_name if track.input_routing_channel else None
            return {"types": types, "channels": channels, "current_type": current_t, "current_channel": current_c}
        except Exception as e:
            self.log_message("Error listing input routing types: " + str(e))
            raise

    def _list_output_routing_types(self, track_index):
        """List available output routing types for a track."""
        try:
            track = self._song.tracks[track_index]
            types = []
            for t in track.available_output_routing_types:
                types.append({"display_name": t.display_name})
            channels = []
            for c in track.available_output_routing_channels:
                channels.append({"display_name": c.display_name})
            current_t = track.output_routing_type.display_name if track.output_routing_type else None
            current_c = track.output_routing_channel.display_name if track.output_routing_channel else None
            return {"types": types, "channels": channels, "current_type": current_t, "current_channel": current_c}
        except Exception as e:
            self.log_message("Error listing output routing types: " + str(e))
            raise

    def _set_input_routing(self, track_index, type_name, channel_name):
        """Set MIDI/Audio input routing on a track. Match by display_name substring."""
        try:
            track = self._song.tracks[track_index]
            result = {"requested_type": type_name, "requested_channel": channel_name}
            if type_name is not None:
                matched = None
                for t in track.available_input_routing_types:
                    if type_name.lower() in t.display_name.lower():
                        matched = t
                        break
                if matched is None:
                    raise ValueError("Input routing type containing '{0}' not found".format(type_name))
                track.input_routing_type = matched
                result["type_set"] = matched.display_name
            if channel_name is not None:
                matched = None
                for c in track.available_input_routing_channels:
                    if channel_name.lower() in c.display_name.lower():
                        matched = c
                        break
                if matched is None:
                    raise ValueError("Input routing channel containing '{0}' not found".format(channel_name))
                track.input_routing_channel = matched
                result["channel_set"] = matched.display_name
            return result
        except Exception as e:
            self.log_message("Error setting input routing: " + str(e))
            raise

    def _set_output_routing(self, track_index, type_name, channel_name):
        """Set Audio/MIDI output routing on a track."""
        try:
            track = self._song.tracks[track_index]
            result = {"requested_type": type_name, "requested_channel": channel_name}
            if type_name is not None:
                matched = None
                for t in track.available_output_routing_types:
                    if type_name.lower() in t.display_name.lower():
                        matched = t
                        break
                if matched is None:
                    raise ValueError("Output routing type containing '{0}' not found".format(type_name))
                track.output_routing_type = matched
                result["type_set"] = matched.display_name
            if channel_name is not None:
                matched = None
                for c in track.available_output_routing_channels:
                    if channel_name.lower() in c.display_name.lower():
                        matched = c
                        break
                if matched is None:
                    raise ValueError("Output routing channel containing '{0}' not found".format(channel_name))
                track.output_routing_channel = matched
                result["channel_set"] = matched.display_name
            return result
        except Exception as e:
            self.log_message("Error setting output routing: " + str(e))
            raise

    def _set_monitoring_state(self, track_index, state):
        """Set monitoring state: 0=In, 1=Auto, 2=Off."""
        try:
            track = self._song.tracks[track_index]
            track.current_monitoring_state = int(state)
            return {"state": track.current_monitoring_state}
        except Exception as e:
            self.log_message("Error setting monitoring: " + str(e))
            raise

    def _group_tracks(self, track_indices):
        """Group consecutive tracks into a Group track via Application View action.
        Live API exposes Song.create_audio_track / create_midi_track but no direct
        group-creation. Use the application view with selection + group action."""
        try:
            if not track_indices or len(track_indices) < 2:
                raise ValueError("Need at least 2 track indices to group")
            track_indices = sorted(track_indices)
            # Verify they're consecutive
            for i in range(len(track_indices)-1):
                if track_indices[i+1] - track_indices[i] != 1:
                    raise ValueError("Tracks must be consecutive to group")
            # Select first track, then use shift-click on last via highlighted_clip_slot
            # Approach: set selected_track to first, then call view's "Group" action via key
            # The Live API does NOT support group creation directly. Use song.view selection + Application().get_control_surfaces() workaround? No.
            # Last resort: use Song.duplicate_track on a placeholder is not it.
            # Actually Live 11+ has Song.create_return_track but not group.
            # We can try app.view's actions but that's not exposed either.
            # Return an explicit error so the caller can fall back to manual.
            raise NotImplementedError("Live Python API does not expose group track creation. Group manually with Cmd+G after selecting these tracks.")
        except Exception as e:
            self.log_message("Error grouping tracks: " + str(e))
            raise

    def _get_device_parameter_display(self, track_index, device_index):
        """Return all device parameters with their human-readable display strings.

        Uses Live's param.str_for_value(value) to get the exact text shown in
        the UI (e.g. '15 ms', '4.00:1', '-10.0 dB').  This resolves normalized
        value ambiguity for attack/release timing and other parameters.
        """
        try:
            if track_index < 0 or track_index >= len(self._song.tracks):
                raise IndexError("Track index out of range")
            track = self._song.tracks[track_index]
            if device_index < 0 or device_index >= len(track.devices):
                raise IndexError("Device index out of range")
            device = track.devices[device_index]
            parameters = []
            for i, param in enumerate(device.parameters):
                try:
                    display = param.str_for_value(param.value)
                except Exception:
                    display = str(param.value)
                parameters.append({
                    "index": i,
                    "name": param.name,
                    "value": param.value,
                    "display": display,
                    "min": param.min,
                    "max": param.max,
                    "is_quantized": param.is_quantized
                })
            return {
                "track_index": track_index,
                "device_index": device_index,
                "device_name": device.name,
                "class_name": device.class_name,
                "parameters": parameters
            }
        except Exception as e:
            self.log_message("Error getting device parameter display: " + str(e))
            raise

    def _get_track_output_meter(self, track_index):
        """Return current output meter levels for a track.

        output_meter_left / output_meter_right are 0.0–1.0 linear peak values
        (1.0 = 0 dBFS).  Converted to dBFS here.  Call during playback for
        meaningful readings; at rest both channels report 0 / -inf dB.
        """
        try:
            import math
            if track_index < 0 or track_index >= len(self._song.tracks):
                raise IndexError("Track index out of range")
            track = self._song.tracks[track_index]
            left  = track.output_meter_left
            right = track.output_meter_right
            def to_db(v):
                if v <= 0:
                    return -200.0
                return round(20.0 * math.log10(v), 2)
            return {
                "track_index": track_index,
                "track_name": track.name,
                "output_meter_left_linear":  round(left,  6),
                "output_meter_right_linear": round(right, 6),
                "output_meter_left_db":  to_db(left),
                "output_meter_right_db": to_db(right),
                "peak_db": to_db(max(left, right))
            }
        except Exception as e:
            self.log_message("Error getting track output meter: " + str(e))
            raise

    def _get_master_output_meter(self):
        """Return current output meter levels for the master track.

        Same linear-to-dBFS conversion as _get_track_output_meter.
        Also returns the master fader normalized value for reference.
        """
        try:
            import math
            master = self._song.master_track
            left  = master.output_meter_left
            right = master.output_meter_right
            def to_db(v):
                if v <= 0:
                    return -200.0
                return round(20.0 * math.log10(v), 2)
            return {
                "output_meter_left_linear":  round(left,  6),
                "output_meter_right_linear": round(right, 6),
                "output_meter_left_db":  to_db(left),
                "output_meter_right_db": to_db(right),
                "peak_db": to_db(max(left, right)),
                "master_fader_norm": round(master.mixer_device.volume.value, 6)
            }
        except Exception as e:
            self.log_message("Error getting master output meter: " + str(e))
            raise

    def _get_scenes(self):
        """Return all scenes with name, color, tempo, time signature and trigger state."""
        try:
            scenes = []
            for i, scene in enumerate(self._song.scenes):
                def _s(getter, default=None):
                    try:
                        return getter()
                    except Exception:
                        return default
                scenes.append({
                    "index": i,
                    "name": _s(lambda: scene.name, ""),
                    "color": _s(lambda: scene.color),
                    "is_triggered": _s(lambda: scene.is_triggered, False),
                    "tempo": _s(lambda: scene.tempo, -1),
                    "time_signature_numerator": _s(
                        lambda: scene.time_signature_numerator, -1),
                    "time_signature_denominator": _s(
                        lambda: scene.time_signature_denominator, -1),
                    "clip_count": _s(
                        lambda: sum(1 for s in scene.clip_slots if s.has_clip), 0),
                })
            return {"count": len(scenes), "scenes": scenes}
        except Exception as e:
            self.log_message("Error getting scenes: " + str(e))
            raise

    def _get_clip_notes(self, track_index, clip_index):
        """Return all MIDI notes of a clip as a list of dicts.

        Each note: pitch, start_time (beats), duration (beats), velocity, mute.
        """
        try:
            if track_index < 0 or track_index >= len(self._song.tracks):
                raise IndexError("Track index out of range")
            track = self._song.tracks[track_index]
            if clip_index < 0 or clip_index >= len(track.clip_slots):
                raise IndexError("Clip index out of range")
            slot = track.clip_slots[clip_index]
            if not slot.has_clip:
                return {"track_index": track_index, "clip_index": clip_index,
                        "has_clip": False, "notes": []}
            clip = slot.clip
            if not clip.is_midi_clip:
                return {"track_index": track_index, "clip_index": clip_index,
                        "has_clip": True, "is_midi_clip": False, "notes": []}

            length = clip.length
            notes_out = []
            # Live 11+ API: get_notes_extended(from_pitch, pitch_span, from_time, time_span)
            try:
                note_vec = clip.get_notes_extended(0, 128, 0.0, length)
                for n in note_vec:
                    notes_out.append({
                        "pitch": int(n.pitch),
                        "start_time": float(n.start_time),
                        "duration": float(n.duration),
                        "velocity": float(n.velocity),
                        "mute": bool(n.mute),
                    })
            except Exception:
                # Fallback to legacy API: get_notes(from_time, from_pitch, time_span, pitch_span)
                raw = clip.get_notes(0.0, 0, length, 128)
                for n in raw:
                    # legacy tuple: (pitch, start_time, duration, velocity, mute)
                    notes_out.append({
                        "pitch": int(n[0]),
                        "start_time": float(n[1]),
                        "duration": float(n[2]),
                        "velocity": float(n[3]),
                        "mute": bool(n[4]),
                    })

            return {
                "track_index": track_index,
                "clip_index": clip_index,
                "has_clip": True,
                "is_midi_clip": True,
                "name": clip.name,
                "length": length,
                "note_count": len(notes_out),
                "notes": notes_out,
            }
        except Exception as e:
            self.log_message("Error getting clip notes: " + str(e))
            raise

    def _clip_meta(self, clip):
        """Extended clip metadata, MIDI- and audio-aware."""
        def _s(g, d=None):
            try: return g()
            except Exception: return d
        out = {
            "name": _s(lambda: clip.name, ""),
            "length": _s(lambda: clip.length),
            "is_midi_clip": _s(lambda: clip.is_midi_clip, False),
            "is_audio_clip": _s(lambda: clip.is_audio_clip, False),
            "is_playing": _s(lambda: clip.is_playing, False),
            "is_recording": _s(lambda: clip.is_recording, False),
            "is_triggered": _s(lambda: clip.is_triggered, False),
            "muted": _s(lambda: clip.muted, False),
            "color": _s(lambda: clip.color),
            "color_index": _s(lambda: clip.color_index),
            "looping": _s(lambda: clip.looping, False),
            "loop_start": _s(lambda: clip.loop_start),
            "loop_end": _s(lambda: clip.loop_end),
            "start_marker": _s(lambda: clip.start_marker),
            "end_marker": _s(lambda: clip.end_marker),
            "signature_numerator": _s(lambda: clip.signature_numerator),
            "signature_denominator": _s(lambda: clip.signature_denominator),
            "gain": _s(lambda: clip.gain),
            "pitch_coarse": _s(lambda: clip.pitch_coarse),
            "pitch_fine": _s(lambda: clip.pitch_fine),
        }
        if out["is_audio_clip"]:
            out["warping"] = _s(lambda: clip.warping, False)
            out["warp_mode"] = _s(lambda: int(clip.warp_mode))
            out["file_path"] = _s(lambda: clip.file_path, "")
            out["sample_length"] = _s(lambda: clip.sample_length)
        return out

    def _get_clip_full_info(self, track_index, clip_index):
        try:
            track = self._song.tracks[track_index]
            slot = track.clip_slots[clip_index]
            if not slot.has_clip:
                return {"has_clip": False}
            return self._clip_meta(slot.clip)
        except Exception as e:
            self.log_message("Error get_clip_full_info: " + str(e))
            raise

    def _track_brief(self, track, index, kind):
        def _s(g, d=None):
            try: return g()
            except Exception: return d
        return {
            "index": index,
            "kind": kind,
            "name": _s(lambda: track.name, ""),
            "mute": _s(lambda: track.mute),
            "solo": _s(lambda: track.solo),
            "volume": _s(lambda: track.mixer_device.volume.value),
            "panning": _s(lambda: track.mixer_device.panning.value),
            "color": _s(lambda: track.color),
            "color_index": _s(lambda: track.color_index),
            "devices": [
                {"index": di, "name": d.name, "class_name": d.class_name,
                 "type": self._get_device_type(d)}
                for di, d in enumerate(track.devices)
            ],
        }

    def _get_return_tracks(self):
        try:
            outs = []
            for i, t in enumerate(self._song.return_tracks):
                outs.append(self._track_brief(t, i, "return"))
            return {"count": len(outs), "tracks": outs}
        except Exception as e:
            self.log_message("Error get_return_tracks: " + str(e))
            raise

    def _get_master_info(self):
        try:
            m = self._song.master_track
            def _s(g, d=None):
                try: return g()
                except Exception: return d
            return {
                "name": "Master",
                "volume": _s(lambda: m.mixer_device.volume.value),
                "panning": _s(lambda: m.mixer_device.panning.value),
                "cue_volume": _s(lambda: m.mixer_device.cue_volume.value),
                "crossfader": _s(lambda: m.mixer_device.crossfader.value),
                "color": _s(lambda: m.color),
                "devices": [
                    {"index": di, "name": d.name, "class_name": d.class_name,
                     "type": self._get_device_type(d)}
                    for di, d in enumerate(m.devices)
                ],
            }
        except Exception as e:
            self.log_message("Error get_master_info: " + str(e))
            raise

    def _get_drum_pads(self, track_index, device_index):
        """Pads of a Drum Rack: pad note number, name, chain, mute/solo."""
        try:
            track = self._song.tracks[track_index]
            device = track.devices[device_index]
            if not getattr(device, "can_have_drum_pads", False):
                return {"is_drum_rack": False}
            pads = []
            for p in device.drum_pads:
                if p.name == "" and len(p.chains) == 0:
                    continue
                pads.append({
                    "note": int(p.note),
                    "name": p.name,
                    "mute": bool(p.mute),
                    "solo": bool(p.solo),
                    "chains": [
                        {"name": c.name,
                         "devices": [d.name for d in c.devices]}
                        for c in p.chains
                    ],
                })
            return {"is_drum_rack": True, "pad_count": len(pads), "pads": pads}
        except Exception as e:
            self.log_message("Error get_drum_pads: " + str(e))
            raise

    def _get_device_full(self, track_index, device_index):
        """Device + all parameters with raw value, min/max and display string."""
        try:
            if track_index == -1:
                device = self._song.master_track.devices[device_index]
                track_name = "Master"
            elif track_index < -1:
                device = self._song.return_tracks[-track_index - 2].devices[device_index]
                track_name = "Return " + str(-track_index - 2)
            else:
                track = self._song.tracks[track_index]
                device = track.devices[device_index]
                track_name = track.name

            params = []
            for pi, p in enumerate(device.parameters):
                try:
                    display = p.str_for_value(p.value)
                except Exception:
                    display = ""
                params.append({
                    "index": pi,
                    "name": p.name,
                    "value": p.value,
                    "min": p.min,
                    "max": p.max,
                    "display": display,
                    "is_quantized": bool(p.is_quantized),
                    "is_enabled": bool(p.is_enabled),
                })
            return {
                "track_name": track_name,
                "device_index": device_index,
                "device_name": device.name,
                "class_name": device.class_name,
                "type": self._get_device_type(device),
                "parameter_count": len(params),
                "parameters": params,
            }
        except Exception as e:
            self.log_message("Error get_device_full: " + str(e))
            raise

    def _get_device_type(self, device):
        """Get the type of a device"""
        try:
            # Simple heuristic - in a real implementation you'd look at the device class
            if device.can_have_drum_pads:
                return "drum_machine"
            elif device.can_have_chains:
                return "rack"
            elif "instrument" in device.class_display_name.lower():
                return "instrument"
            elif "audio_effect" in device.class_name.lower():
                return "audio_effect"
            elif "midi_effect" in device.class_name.lower():
                return "midi_effect"
            else:
                return "unknown"
        except:
            return "unknown"
    
    def get_browser_tree(self, category_type="all"):
        """
        Get a simplified tree of browser categories.
        
        Args:
            category_type: Type of categories to get ('all', 'instruments', 'sounds', etc.)
            
        Returns:
            Dictionary with the browser tree structure
        """
        try:
            # Access the application's browser instance instead of creating a new one
            app = self.application()
            if not app:
                raise RuntimeError("Could not access Live application")
                
            # Check if browser is available
            if not hasattr(app, 'browser') or app.browser is None:
                raise RuntimeError("Browser is not available in the Live application")
            
            # Log available browser attributes to help diagnose issues
            browser_attrs = [attr for attr in dir(app.browser) if not attr.startswith('_')]
            self.log_message("Available browser attributes: {0}".format(browser_attrs))
            
            result = {
                "type": category_type,
                "categories": [],
                "available_categories": browser_attrs
            }
            
            # Helper function to process a browser item and its children
            def process_item(item, depth=0):
                if not item:
                    return None
                
                result = {
                    "name": item.name if hasattr(item, 'name') else "Unknown",
                    "is_folder": hasattr(item, 'children') and bool(item.children),
                    "is_device": hasattr(item, 'is_device') and item.is_device,
                    "is_loadable": hasattr(item, 'is_loadable') and item.is_loadable,
                    "uri": item.uri if hasattr(item, 'uri') else None,
                    "children": []
                }
                
                
                return result
            
            # Process based on category type and available attributes
            if (category_type == "all" or category_type == "instruments") and hasattr(app.browser, 'instruments'):
                try:
                    instruments = process_item(app.browser.instruments)
                    if instruments:
                        instruments["name"] = "Instruments"  # Ensure consistent naming
                        result["categories"].append(instruments)
                except Exception as e:
                    self.log_message("Error processing instruments: {0}".format(str(e)))
            
            if (category_type == "all" or category_type == "sounds") and hasattr(app.browser, 'sounds'):
                try:
                    sounds = process_item(app.browser.sounds)
                    if sounds:
                        sounds["name"] = "Sounds"  # Ensure consistent naming
                        result["categories"].append(sounds)
                except Exception as e:
                    self.log_message("Error processing sounds: {0}".format(str(e)))
            
            if (category_type == "all" or category_type == "drums") and hasattr(app.browser, 'drums'):
                try:
                    drums = process_item(app.browser.drums)
                    if drums:
                        drums["name"] = "Drums"  # Ensure consistent naming
                        result["categories"].append(drums)
                except Exception as e:
                    self.log_message("Error processing drums: {0}".format(str(e)))
            
            if (category_type == "all" or category_type == "audio_effects") and hasattr(app.browser, 'audio_effects'):
                try:
                    audio_effects = process_item(app.browser.audio_effects)
                    if audio_effects:
                        audio_effects["name"] = "Audio Effects"  # Ensure consistent naming
                        result["categories"].append(audio_effects)
                except Exception as e:
                    self.log_message("Error processing audio_effects: {0}".format(str(e)))
            
            if (category_type == "all" or category_type == "midi_effects") and hasattr(app.browser, 'midi_effects'):
                try:
                    midi_effects = process_item(app.browser.midi_effects)
                    if midi_effects:
                        midi_effects["name"] = "MIDI Effects"
                        result["categories"].append(midi_effects)
                except Exception as e:
                    self.log_message("Error processing midi_effects: {0}".format(str(e)))
            
            # Try to process other potentially available categories
            for attr in browser_attrs:
                if attr not in ['instruments', 'sounds', 'drums', 'audio_effects', 'midi_effects'] and \
                   (category_type == "all" or category_type == attr):
                    try:
                        item = getattr(app.browser, attr)
                        if hasattr(item, 'children') or hasattr(item, 'name'):
                            category = process_item(item)
                            if category:
                                category["name"] = attr.capitalize()
                                result["categories"].append(category)
                    except Exception as e:
                        self.log_message("Error processing {0}: {1}".format(attr, str(e)))
            
            self.log_message("Browser tree generated for {0} with {1} root categories".format(
                category_type, len(result['categories'])))
            return result
            
        except Exception as e:
            self.log_message("Error getting browser tree: {0}".format(str(e)))
            self.log_message(traceback.format_exc())
            raise
    
    def get_browser_items_at_path(self, path):
        """
        Get browser items at a specific path.
        
        Args:
            path: Path in the format "category/folder/subfolder"
                 where category is one of: instruments, sounds, drums, audio_effects, midi_effects
                 or any other available browser category
                 
        Returns:
            Dictionary with items at the specified path
        """
        try:
            # Access the application's browser instance instead of creating a new one
            app = self.application()
            if not app:
                raise RuntimeError("Could not access Live application")
                
            # Check if browser is available
            if not hasattr(app, 'browser') or app.browser is None:
                raise RuntimeError("Browser is not available in the Live application")
            
            # Log available browser attributes to help diagnose issues
            browser_attrs = [attr for attr in dir(app.browser) if not attr.startswith('_')]
            self.log_message("Available browser attributes: {0}".format(browser_attrs))
                
            # Parse the path
            path_parts = path.split("/")
            if not path_parts:
                raise ValueError("Invalid path")
            
            # Determine the root category
            root_category = path_parts[0].lower()
            current_item = None
            
            # Check standard categories first
            if root_category == "instruments" and hasattr(app.browser, 'instruments'):
                current_item = app.browser.instruments
            elif root_category == "sounds" and hasattr(app.browser, 'sounds'):
                current_item = app.browser.sounds
            elif root_category == "drums" and hasattr(app.browser, 'drums'):
                current_item = app.browser.drums
            elif root_category == "audio_effects" and hasattr(app.browser, 'audio_effects'):
                current_item = app.browser.audio_effects
            elif root_category == "midi_effects" and hasattr(app.browser, 'midi_effects'):
                current_item = app.browser.midi_effects
            else:
                # Try to find the category in other browser attributes
                found = False
                for attr in browser_attrs:
                    if attr.lower() == root_category:
                        try:
                            current_item = getattr(app.browser, attr)
                            found = True
                            break
                        except Exception as e:
                            self.log_message("Error accessing browser attribute {0}: {1}".format(attr, str(e)))
                
                if not found:
                    # If we still haven't found the category, return available categories
                    return {
                        "path": path,
                        "error": "Unknown or unavailable category: {0}".format(root_category),
                        "available_categories": browser_attrs,
                        "items": []
                    }
            
            # Navigate through the path
            for i in range(1, len(path_parts)):
                part = path_parts[i]
                if not part:  # Skip empty parts
                    continue
                
                if not hasattr(current_item, 'children'):
                    return {
                        "path": path,
                        "error": "Item at '{0}' has no children".format('/'.join(path_parts[:i])),
                        "items": []
                    }
                
                found = False
                for child in current_item.children:
                    if hasattr(child, 'name') and child.name.lower() == part.lower():
                        current_item = child
                        found = True
                        break
                
                if not found:
                    return {
                        "path": path,
                        "error": "Path part '{0}' not found".format(part),
                        "items": []
                    }
            
            # Get items at the current path
            items = []
            if hasattr(current_item, 'children'):
                for child in current_item.children:
                    item_info = {
                        "name": child.name if hasattr(child, 'name') else "Unknown",
                        "is_folder": hasattr(child, 'children') and bool(child.children),
                        "is_device": hasattr(child, 'is_device') and child.is_device,
                        "is_loadable": hasattr(child, 'is_loadable') and child.is_loadable,
                        "uri": child.uri if hasattr(child, 'uri') else None
                    }
                    items.append(item_info)
            
            result = {
                "path": path,
                "name": current_item.name if hasattr(current_item, 'name') else "Unknown",
                "uri": current_item.uri if hasattr(current_item, 'uri') else None,
                "is_folder": hasattr(current_item, 'children') and bool(current_item.children),
                "is_device": hasattr(current_item, 'is_device') and current_item.is_device,
                "is_loadable": hasattr(current_item, 'is_loadable') and current_item.is_loadable,
                "items": items
            }
            
            self.log_message("Retrieved {0} items at path: {1}".format(len(items), path))
            return result
            
        except Exception as e:
            self.log_message("Error getting browser items at path: {0}".format(str(e)))
            self.log_message(traceback.format_exc())
            raise
