// Derived from upstream Arduino_code/Servo.ino, commit af571d9b5062f4ec1385107691d600476ef05d2e.
// Original angleToPulse (100..600), 27MHz setting, 50Hz request, S<n>A<angle>
// parser and 1 degree / 100ms movement are retained.
// Only desktop arming, stop/watchdog, channel mapping and bounded DIST timeout added.
#include <Wire.h>
#include <Adafruit_PWMServoDriver.h>

// Create PWM driver instance with default address 0x40
Adafruit_PWMServoDriver pwm = Adafruit_PWMServoDriver();

// Define constants for servos
#define SERVO_COUNT 9      // Number of servos connected
#define SERVO_FREQ 50      // Standard servo frequency (50Hz)
#define SERVOMIN 100       // This is the 'minimum' pulse length count (out of 4096)
#define SERVOMAX 600       // This is the 'maximum' pulse length count (out of 4096)
#define MOVEMENT_SPEED 100 // Delay between steps in milliseconds (lower = faster)
#define STEP_SIZE 1        // Size of each step in degrees (smaller = smoother, but slower)

// Ultrasonic sensor pins
#define TRIG_PIN 12       // Optional HC-SR04 TRIG -> D12; D7 is reserved for PCA9685 OE.
#define ECHO_PIN 8        // Connect ultrasonic ECHO pin to Arduino digital pin 8 white wire

// Desktop wiring adapter: original S1..S6 IDs -> current physical PCA channels.
// S1 base, S2 shoulder, S3 elbow, S4 wrist pitch, S5 gripper, S6 wrist roll.
const byte OE_PIN=7;
const int CHANNEL_MAP[SERVO_COUNT]={0,1,2,4,5,3,-1,-1,-1};
byte enabledMask=0;
bool halted=true;
unsigned long lastHeartbeat=0;
// Ultrasonic sensor variables
unsigned long distanceSum = 0;
int distanceCount = 0;
unsigned long lastDistanceTime = 0;
bool measuringDistance = false;

// Buffer for incoming serial data
const int MAX_BUFFER = 64;
char inputBuffer[MAX_BUFFER];
int bufferIndex = 0;

// Current position of each servo (in degrees)
int servoPositions[SERVO_COUNT] = {90, 90, 90, 90, 90, 90, 70, 90, 90}; // Initialize all servos to 90 degrees

// Target positions for smooth movement
int servoTargets[SERVO_COUNT] = {90, 90, 90, 90, 90, 90, 70, 90, 90};

// Flag to indicate if any servo needs to move
bool movementNeeded = false;

// Flag to track if we're executing a movement sequence
bool executingMovement = false;

// Flag to track if a new command was received
bool newCommandReceived = false;

void setup() {
  pinMode(OE_PIN,OUTPUT);digitalWrite(OE_PIN,HIGH);
  // Initialize serial communication
  Serial.begin(9600);
  Serial.println("Robotic Arm Servo Controller with Smooth Movement and Ultrasonic Sensor");
  Serial.println("Format: 'S<servo_num>A<angle>' (e.g., 'S1A120' sets servo 1 to 120 degrees)");
  Serial.println("Multiple commands can be sent at once (e.g., 'S1A90S2A45S3A180')");
  Serial.println("Send 'GET' to measure distance for one minute and receive average");
  Serial.println("Send 'DIST' to get immediate distance measurement");
  
  // Setup ultrasonic sensor pins
  pinMode(TRIG_PIN, OUTPUT);
  pinMode(ECHO_PIN, INPUT);
  
  // Initialize PWM driver
  pwm.begin();
  
  // Configure oscillator and frequency
  pwm.setOscillatorFrequency(27000000); // 27MHz
  pwm.setPWMFreq(SERVO_FREQ);           // 50Hz for standard servos
  
  // Use faster I2C communication (400kHz)
  Wire.setClock(400000);
  
  // Desktop: wait for explicit ARM, do not move nine servos on upload/reset.
  for(byte ch=0;ch<16;ch++)pwm.setPWM(ch,0,4096);
  lastHeartbeat=millis();
  Serial.println("READY REPO1");
  printState();
}

void loop() {
  // Check for serial data
  while (Serial.available() > 0) {
    char c = Serial.read();
    
    // If we get a newline or carriage return, process the command
    if (c == '\n' || c == '\r') {
      if (bufferIndex > 0) {
        inputBuffer[bufferIndex] = '\0'; // Null-terminate the string
        
        // Extra control envelope; upstream S<n>A<angle> commands stay unchanged.
        if (handleDesktopCommand(inputBuffer)) { bufferIndex=0; continue; }
        if (halted) { Serial.println("ERR NOT_ARMED"); bufferIndex=0; continue; }
        // Check for distance measurement commands
        if (strcmp(inputBuffer, "GET") == 0) {
          startDistanceMeasurement();
        } 
        else if (strcmp(inputBuffer, "DIST") == 0) {
          sendImmediateDistance();
        }
        else {
          if (!validateDesktopMove(inputBuffer)) { bufferIndex=0; continue; }
          // Parse and set targets for servo movement
          parseAndExecuteCommand(inputBuffer);
          
          // Set flags for new movement
          executingMovement = true;
          newCommandReceived = true;
        }
        
        // Reset buffer
        bufferIndex = 0;
      }
    } 
    // Otherwise, add the character to the buffer if there's space
    else if (bufferIndex < MAX_BUFFER - 1) {
      inputBuffer[bufferIndex++] = c;
    }
  }
  
  if(enabledMask&&!halted&&millis()-lastHeartbeat>2500){
    stopMovement();Serial.println("FAULT WATCHDOG");printState();
  }
  // Original update step and delay, while explicitly enabled.
  if(!halted)updateServoPositions();
  
  // Handle distance measurements if active
  if (measuringDistance) {
    updateDistanceMeasurement();
  }
}

// Get and send immediate distance measurement
void sendImmediateDistance() {
  int distance = measureDistance();
  Serial.print("DISTC");
  Serial.println(distance);
}

// Start the distance measurement process
void startDistanceMeasurement() {
  Serial.println("Starting distance measurement for 60 seconds...");
  measuringDistance = true;
  distanceSum = 0;
  distanceCount = 0;
  lastDistanceTime = millis();
}

// Update distance measurements over time
void updateDistanceMeasurement() {
  // Take a measurement every second
  unsigned long currentTime = millis();
  if (currentTime - lastDistanceTime >= 1000) {
    // Get a distance reading
    int distance = measureDistance();
    
    // Add to our running total
    distanceSum += distance;
    distanceCount++;
    
    lastDistanceTime = currentTime;
    
    // Check if we've completed our minute of measurements
    if (distanceCount >= 60) {
      // Calculate average distance
      int avgDistance = distanceSum / distanceCount;
      
      // Send the formatted result
      Serial.print("DISTC");
      Serial.println(avgDistance);
      
      // Reset measurement state
      measuringDistance = false;
    }
  }
}

// Measure distance using the ultrasonic sensor
int measureDistance() {
  // Clear the trigger pin
  digitalWrite(TRIG_PIN, LOW);
  delayMicroseconds(2);
  
  // Set the trigger pin HIGH for 10 microseconds
  digitalWrite(TRIG_PIN, HIGH);
  delayMicroseconds(10);
  digitalWrite(TRIG_PIN, LOW);
  
  // Read the echo pin, returns the sound wave travel time in microseconds
  long duration = pulseIn(ECHO_PIN, HIGH, 25000UL);
  
  // Calculate the distance
  // Speed of sound is approximately 343 meters per second or 0.0343 cm/microsecond
  // Distance = (time × speed) / 2 (divided by 2 because sound travels to object and back)
  int distance = duration * 0.0343 / 2;
  
  return distance;
}

// Update servo positions with smooth movement
void updateServoPositions() {
  // Reset movement flag for this cycle
  movementNeeded = false;
  
  // Check each servo to see if it needs to move toward target
  for (int i = 0; i < SERVO_COUNT; i++) {
    if (servoPositions[i] != servoTargets[i]) {
      movementNeeded = true;
      
      // Determine direction and move one step
      if (servoPositions[i] < servoTargets[i]) {
        servoPositions[i] = min(servoPositions[i] + STEP_SIZE, servoTargets[i]);
      } else {
        servoPositions[i] = max(servoPositions[i] - STEP_SIZE, servoTargets[i]);
      }
      
      // Update servo position
      setServoAngle(i, servoPositions[i]);
    }
  }
  
  // If any servo moved, add a small delay
  if (movementNeeded) {
    delay(MOVEMENT_SPEED);
  }
  // If we were executing a movement and now all servos are at their targets
  else if (executingMovement) {
    // Print confirmation only once per command sequence
    Serial.println("OK");
    
    // Print the final positions for verification
    // for (int i = 0; i < SERVO_COUNT; i++) {
    //   Serial.print("Servo ");
    //   Serial.print(i + 1);
    //   Serial.print(": ");
    //   Serial.print(servoPositions[i]);
    //   Serial.println(" degrees");
    // }
    
    // Reset movement flag
    executingMovement = false;
  }
}

// Parse and execute commands from the input buffer
void parseAndExecuteCommand(char* buffer) {
  int index = 0;
  bool anyValidCommand = false;
  
  Serial.print("Received command: ");
  Serial.println(buffer);
  
  // Continue parsing until we reach the end of the buffer
  while (buffer[index] != '\0') {
    // Look for 'S' followed by servo number
    if (buffer[index] == 'S' || buffer[index] == 's') {
      index++; // Move past 'S'
      
      // Extract servo number
      int servoNum = 0;
      while (isDigit(buffer[index])) {
        servoNum = servoNum * 10 + (buffer[index] - '0');
        index++;
      }
      
      // Adjust for zero-based indexing
      servoNum--; 
      
      // Check if servo number is valid
      if (servoNum >= 0 && servoNum < SERVO_COUNT) {
        // Look for 'A' followed by angle
        if (buffer[index] == 'A' || buffer[index] == 'a') {
          index++; // Move past 'A'
          
          // Extract angle
          int angle = 0;
          while (isDigit(buffer[index])) {
            angle = angle * 10 + (buffer[index] - '0');
            index++;
          }
          
          // Check if angle is valid
          if (angle >= 0 && angle <= 180) {
            // Set target angle (actual movement happens in updateServoPositions)
            servoTargets[servoNum] = angle;
            anyValidCommand = true;
            
            Serial.print("Setting Servo ");
            Serial.print(servoNum + 1);
            Serial.print(" target to ");
            Serial.print(angle);
            Serial.println(" degrees");
          } else {
            Serial.print("Error: Angle must be between 0 and 180 degrees (received ");
            Serial.print(angle);
            Serial.println(")");
          }
        } else {
          // Skip invalid characters
          index++;
        }
      } else {
        Serial.print("Error: Invalid servo number ");
        Serial.print(servoNum + 1);
        Serial.print(". Must be between 1 and ");
        Serial.println(SERVO_COUNT);
        // Skip this command
        while (buffer[index] != '\0' && buffer[index] != 'S' && buffer[index] != 's') {
          index++;
        }
      }
    } else {
      // Skip any other characters
      index++;
    }
  }
  
  if (anyValidCommand) {
    Serial.println("Executing smooth movement...");
  } else {
    Serial.println("No valid commands found in input");
  }
}

// Convert angle (0-180) to pulse length (SERVOMIN-SERVOMAX)
int angleToPulse(int angle) {
  // Constrain angle to valid range
  angle = constrain(angle, 0, 180);
  
  // Map angle from 0-180 to SERVOMIN-SERVOMAX
  return map(angle, 0, 180, SERVOMIN, SERVOMAX);
}

// Set a servo to a specific angle
void setServoAngle(int servoNum, int angle) {
  // Additional check to ensure servo number is valid
  if (servoNum >= 0 && servoNum < SERVO_COUNT) {
    int pulse = angleToPulse(angle);
    int channel=CHANNEL_MAP[servoNum];
    if(channel>=0&&(enabledMask&(1<<channel)))pwm.setPWM(channel, 0, pulse);
  }
}

void printState(){
  Serial.print("STATE ");Serial.print(enabledMask);Serial.print(' ');Serial.print(halted);Serial.print(' ');Serial.print(executingMovement);
  for(byte i=0;i<6;i++){Serial.print(' ');Serial.print(servoPositions[i]);}Serial.println();
}
void stopMovement(){
  halted=true;executingMovement=false;movementNeeded=false;measuringDistance=false;
  for(byte i=0;i<SERVO_COUNT;i++)servoTargets[i]=servoPositions[i];
}
bool handleDesktopCommand(char *buffer){
  if(!strcmp(buffer,"PING")){lastHeartbeat=millis();return true;}
  if(!strcmp(buffer,"HELLO")){Serial.println("READY REPO1");return true;}
  if(!strcmp(buffer,"STATUS")){printState();return true;}
  if(!strcmp(buffer,"STOP")){stopMovement();Serial.println("ACK STOP");printState();return true;}
  if(!strcmp(buffer,"OFF")){stopMovement();digitalWrite(OE_PIN,HIGH);enabledMask=0;Serial.println("ACK OFF");printState();return true;}
  if(!strncmp(buffer,"ARM ",4)){
    int mask;int angle[6];char tail;
    int count=sscanf(buffer,"ARM %d %d %d %d %d %d %d %c",&mask,&angle[0],&angle[1],&angle[2],&angle[3],&angle[4],&angle[5],&tail);
    if(count!=7||mask<1||mask>63||executingMovement){Serial.println("ERR ARM_FORMAT_OR_BUSY");return true;}
    for(byte i=0;i<6;i++)if(angle[i]<0||angle[i]>180){Serial.println("ERR ANGLE");return true;}
    digitalWrite(OE_PIN,HIGH);enabledMask=mask;
    for(byte ch=0;ch<16;ch++)pwm.setPWM(ch,0,4096);
    for(byte i=0;i<6;i++){servoPositions[i]=servoTargets[i]=angle[i];setServoAngle(i,angle[i]);}
    halted=false;lastHeartbeat=millis();digitalWrite(OE_PIN,LOW);Serial.println("ACK ARM");printState();return true;
  }
  return false;
}
bool validateDesktopMove(char *buffer){
  if(executingMovement){Serial.println("ERR BUSY");return false;}
  // Validate the entire batch before upstream parser changes any targets.
  const char *p=buffer;bool found=false;
  while(*p){
    if(*p!='S'&&*p!='s'){Serial.println("ERR FORMAT");return false;}p++;
    if(!isDigit(*p)){Serial.println("ERR FORMAT");return false;}
    unsigned int id=0;while(isDigit(*p)){id=id*10+(*p++-'0');if(id>9){Serial.println("ERR SERVO");return false;}}
    if(*p!='A'&&*p!='a'){Serial.println("ERR FORMAT");return false;}p++;
    if(!isDigit(*p)){Serial.println("ERR FORMAT");return false;}
    unsigned int angle=0;while(isDigit(*p)){angle=angle*10+(*p++-'0');if(angle>180){Serial.println("ERR ANGLE");return false;}}
    if(id<1||id>6||CHANNEL_MAP[id-1]<0||!(enabledMask&(1<<CHANNEL_MAP[id-1]))){Serial.println("ERR CHANNEL_NOT_ENABLED");return false;}
    found=true;
  }
  if(!found)Serial.println("ERR FORMAT");
  return found;
}
