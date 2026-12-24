#Imports - standard Pyhton library
import hmac                        #Authentication
from hashlib import sha1           #Authentication 
import logging                     #Logging
import select                      #Check if socket is readable
import struct                      #Parsing structure
import json                        #Parsing JSON 

#Imports - websocket 
from websocket import create_connection

#Constants
CMD_GETPUBLICKEY = 'jdev/sys/getPublicKey'

WS_BIN_HDR_STRUCT              = '<c c 2c I'
WS_BIN_EV_DATA_STRUCT          = '<l H H 8s d'
WS_BIN_EVTEXT_HDR_STRUCT      = '<l H H 8s l H H 8s L'

WS_BIN_EV_DATA_LENGTH = 24
WS_BIN_EV_TEXT_DATA_LENGTH = 36

WS_DT_TEXT      = 0x00  #Textmessage
WS_DT_FILE      = 0x01  #angeforderte Datei
WS_DT_EVENT     = 0x02  #Eventdaten
WS_DT_EVENTTEXT = 0x03  #Texteventdaten
WS_DT_DAYTIMER  = 0x04  #Schaltuhreventdaten

WS_CMD_GETKEY2              = 'jdev/sys/getkey2/admin'
WS_CMD_GETTOKEN             = 'jdev/sys/getjwt/' 
WS_CMD_LOX_APP_VERSION      = 'jdev/sps/LoxAPPversion3'
WS_CMD_ENABLE_STATUS_UPDATE = 'dev/sps/enablestatusupdate' 
WS_CMD_STRUCTURE_FILE       = 'data/LoxAPP3.json'
WS_CMD_CONTROL_COMMAND      = 'jdev/sps/io/{}'
WS_CMD_SECURED_DETAILS      = 'jdev/sps/io/{}/securedDetails'

WS_RESPONSE_LL                = 'LL'
WS_RESPONSE_ATTRIBUTE_CONTROL = 'control'
WS_RESPONSE_ATTRIBUTE_VALUE   = 'value'
WS_RESPONSE_ATTRIBUTE_CODE    = 'Code'
WS_RESPONSE_CODE_VALID        = 200

TCP_TIMEOUT     = 5

ENCODING_UTF8 = 'utf8'

class WebSocketClientException(Exception):
    def __init__(self, msg = ''):
        self._msg = msg
    def __str__(self):
        return repr(self._msg)
      
class WebSocketClient:        
    def __init__(self, connection_configuration, on_status_update):
        self._logger = logging.getLogger('WebSocketClient')
        self._connection_configuration = connection_configuration 
         
        self._ws = None
        self._key  = ''
        self._salt = ''
        self.connect()
        self._on_status_update = on_status_update        
        
    def connect(self):
        try:          
            #Create WebSocket             
            self._ws = create_connection("ws://{}:{}/ws/rfc6455".format(self._connection_configuration.ipaddress, self._connection_configuration.port))

            #Get auth key and salt 
            self._get_auth_key_and_salt()

            #Hash user and password 
            hmac = self._hash_pw(self._key, self._salt, self._connection_configuration.username, self._connection_configuration.password)

            #Request token
            message = WS_CMD_GETTOKEN + hmac + "/{}/2/0edfc5f9a-df3f-4cad-9dddcdc42c732be2/nodeloxwsapi".format(self._connection_configuration.username) 
                                    		        
            self.write_websocket_msg_waited(message)

        except:
            self._connection_error('Socket connect failed!')

    def _hash_pw(self, key, salt, user, pw):
        pwhash = sha1('{}:{}'.format(pw, salt)).hexdigest().upper()
        return hmac.new(key, '{}:{}'.format(
               user, pwhash), sha1).hexdigest().upper()
                   
    def _get_auth_key_and_salt(self):
        value = self.write_websocket_msg_waited(WS_CMD_GETKEY2)
        self._key = value['key'].decode('hex')
        self._salt = value['salt']
                                        
    def close(self):
        if(self._ws is not None):
            self._ws.close()
        
    def write_websocket_msg(self, msg):
        self._logger.debug('write_websocket_msg: <{}>'.format(msg))   
        self._ws.send(msg)

    def write_websocket_msg_waited(self, msg):
        self.write_websocket_msg(msg)
        resp = self._read_msg_waited()
        return self._parse_response(msg, resp)        
 
    def _parse_response(self, msg, response):
        resp = response.replace('code', WS_RESPONSE_ATTRIBUTE_CODE)
        resp_json = json.loads(resp)    

        if(msg.find(resp_json[WS_RESPONSE_LL][WS_RESPONSE_ATTRIBUTE_CONTROL]) == ''):
            self._connection_error('Invalid response! Control not correct!')
             
        try:
            code = int(resp_json[WS_RESPONSE_LL][WS_RESPONSE_ATTRIBUTE_CODE])
        except ValueError:
            self._connection_error('Invalid response! Code is not a number!')
                                
        if(code != WS_RESPONSE_CODE_VALID):
            self._connection_error('Invalid response! Response status invalid!')
                    
        return resp_json[WS_RESPONSE_LL][WS_RESPONSE_ATTRIBUTE_VALUE]
        
    def _connection_error(self, msg):
        self.close()
        raise WebSocketClientException(msg)
       
    def get_app_version(self):
        return self.write_websocket_msg_waited(WS_CMD_LOX_APP_VERSION)

    def get_structure_file(self):
        self.write_websocket_msg(WS_CMD_STRUCTURE_FILE)
        self._ws.recv()
                      
        return self._read_msg_waited() 
        
    def enable_status_update(self):
        self.write_websocket_msg(WS_CMD_ENABLE_STATUS_UPDATE)
        
    def send_command(self, command):
        return self.write_websocket_msg_waited(WS_CMD_CONTROL_COMMAND.format(command))
               
    def get_secured_details(self, uuid):
        return self.write_websocket_msg_waited(WS_CMD_SECURED_DETAILS.format(uuid))
    
    def get_image(self, image):
        self.write_websocket_msg(image)
        return self._read_msg_waited() 
                                      
    def _read_msg_waited(self, timeout = TCP_TIMEOUT):
        return self._read_msg_internal(timeout, waited = True)
    
    def _read_msg_internal(self, timeout = TCP_TIMEOUT, waited = False):
        self._logger.debug('Read msg internal: timeout: <{}>, waited: <{}>'.format(timeout, waited))
        
        while(True):
            input_ready, output_ready, except_ready = select.select([self._ws.sock],[],[], timeout)
        
            if(len(input_ready) == 0) or (input_ready[0] != self._ws.sock):
                return None
        
            str = self._ws.recv()
            
            if((len(str) == 0) and waited == False):
                return None
       
            elif(len(str) == 0): 
                self._logger.debug('Read msg internal: No message reveived')
                raise WebSocketClientException('No message reveived!')
        
            header_data_array = str 
        
            #message received - parse header
            header_data = struct.unpack_from(WS_BIN_HDR_STRUCT, header_data_array, 0)
                        
            content_data_array = self._ws.recv()
                        
            #Text received
            if(int(header_data[1].encode('hex'), 16) == WS_DT_TEXT):
                self._logger.debug('Read msg internal: text received: <{}>'.format(content_data_array))
                return content_data_array 
                
            #File received
            if(int(header_data[1].encode('hex'), 16) == WS_DT_FILE):
                return content_data_array 
               
            #Value Event received
            elif(int(header_data[1].encode('hex'), 16) == WS_DT_EVENT): 
                index = 0
                while index < header_data[4] / WS_BIN_EV_DATA_LENGTH:
                    #Convert string to struct-array
                    event_data = struct.unpack_from(WS_BIN_EV_DATA_STRUCT, content_data_array, index * WS_BIN_EV_DATA_LENGTH)

                    #Calculate UUID
                    eventUUID = self._get_uuid(event_data[0], event_data[1], event_data[2], event_data[3])
                    
                    #Get event value
                    eventValue = event_data[4]
                    index += 1  

                    if(self._on_status_update is not None):
                        self._on_status_update(eventUUID, eventValue) 
            
            #Text event received
            elif(int(header_data[1].encode('hex'), 16) == WS_DT_EVENTTEXT):
                index = 0
                while index < header_data[4]:
                    #Convert string to struct-array
                    event_data = struct.unpack_from(WS_BIN_EVTEXT_HDR_STRUCT, content_data_array, index)
            
                    #Calculate UUID
                    eventUUID = self._get_uuid(event_data[0], event_data[1], event_data[2], event_data[3])

                    #Calculate UUID Icon
                    eventUUIDIcon = self._get_uuid(event_data[4], event_data[5], event_data[6], event_data[7])
                    
                    index += WS_BIN_EV_TEXT_DATA_LENGTH
                    
                    # Get event value
                    eventDataLength = 0
                    if event_data[8] is not None:
                        eventDataLength = event_data[8]

                    eventValue = content_data_array[index:index+eventDataLength]
                    index += eventDataLength
                    if index%4 != 0:
                        index += (4-index%4)
                    
                    if(self._on_status_update is not None):
                        self._on_status_update(eventUUID, eventValue) 

    def _get_uuid(self, uuid1, uuid2, uuid3, uuid4):
        uuid1 = hex(uuid1)
        uuid1 = uuid1[2:len(uuid1)].zfill(8)

        uuid2 = hex(uuid2)
        uuid2 = uuid2[2:len(uuid2)].zfill(4)

        uuid3 = hex(uuid3)
        uuid3 = uuid3[2:len(uuid3)].zfill(4)

        uuid4 = uuid4.encode('hex')

        return "-".join([uuid1, uuid2, uuid3, uuid4])
    
    def execute(self):
        while (True):
            if(self._read_msg_internal(0, False) is None):
                break
            
